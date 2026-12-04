import { createStore } from '/js/AlpineStore.js';
import { callJsonApi } from '/js/api.js';
import { toastFrontendError } from '/components/notifications/notification-store.js';

const API = '/plugins/a0_pocket/admin/pairing';

export const store = createStore('a0pocketPair', {
  loaded: false, loginSet: true, busy: false, mounted: false,
  url: '', code: '', expiresAt: 0, phones: [], _timer: null, now: 0, _tick: null,

  async api(action, data = {}) {
    const r = await callJsonApi(API, { action, ...data });
    if (!r?.ok) throw new Error(r?.error || 'A0 Pocket could not finish this action.');
    return r;
  },
  toast(message) { toastFrontendError(message, 'A0 Pocket', 8, 'a0-pocket'); },

  async mount() {
    this.mounted = true;
    this.url = window.location.origin;
    try {
      const s = await this.api('status');
      this.loginSet = Boolean(s.login_set);
      await this.refresh();
    } catch (e) { this.toast(e.message); }
    this.loaded = true;
    this.poll();
  },
  unmount() {
    this.mounted = false; clearTimeout(this._timer); this._timer = null;
    clearInterval(this._tick); this._tick = null; this.code = '';
  },
  poll() {
    clearTimeout(this._timer);
    if (!this.mounted) return;
    this._timer = setTimeout(async () => {
      try { await this.refresh(); } catch (e) { console.warn('A0 Pocket:', e.message); }
      if (this.code && Date.now() / 1000 > this.expiresAt) {
        this.code = ''; this.clearQr(); clearInterval(this._tick); this._tick = null;
      }
      this.poll();
    }, 10000);
  },
  async refresh() { this.phones = (await this.api('list')).phones || []; },

  isHttps() { return /^https:\/\/[^\s/]+/i.test((this.url || '').trim()); },
  payload() { return JSON.stringify({ a0pocket: 1, url: this.url.trim().replace(/\/+$/, ''), code: this.code }); },
  clearQr() { const el = document.getElementById('a0pocket-qr'); if (el) { el.innerHTML = ''; el.removeAttribute('data-payload'); } },
  drawQr() {
    this.clearQr();
    if (!this.code || !this.isHttps()) return;
    const el = document.getElementById('a0pocket-qr');
    if (!el || !globalThis.QRCode) return;
    try {
      new globalThis.QRCode(el, { text: this.payload(), width: 192, height: 192,
        colorDark: '#000000', colorLight: '#ffffff', correctLevel: globalThis.QRCode.CorrectLevel.M });
      el.setAttribute('data-payload', this.payload());
    } catch (e) { el.textContent = 'The QR code could not be drawn. Type the address and the code on the phone.'; }
  },

  async makeCode() {
    this.busy = true;
    try {
      const r = await this.api('make_code');
      this.code = r.code; this.expiresAt = r.expires_at; this.now = Date.now() / 1000;
      clearInterval(this._tick);
      this._tick = setInterval(() => { this.now = Date.now() / 1000; }, 1000);
      setTimeout(() => this.drawQr(), 0);
    } catch (e) { this.toast(e.message); }
    this.busy = false;
  },
  expiryText() {
    const left = Math.max(0, Math.round(this.expiresAt - this.now));
    return left ? `Works for ${Math.ceil(left / 60)} more minute(s).` : 'This code has ended. Make a new one.';
  },
  phoneLine(p) {
    const seen = p.last_seen ? new Date(p.last_seen * 1000).toLocaleString() : 'never';
    const now = p.sockets ? ` · connected now (${p.sockets})` : '';
    return `App ${p.app_version || '?'} · contract ${p.contract || '?'} · last seen ${seen}${now} · ${p.calls_24h} calls, ${p.errors_24h} errors in the last day`;
  },
  async remove(p) {
    if (!confirm(`Remove ${p.name} (${p.id})? That phone can no longer reach this Agent Zero.`)) return;
    this.busy = true;
    try { await this.api('remove', { device_id: p.id }); await this.refresh(); } catch (e) { this.toast(e.message); }
    this.busy = false;
  },
  async removeAll() {
    if (!confirm('Remove ALL paired phones? None of them can reach this Agent Zero until it is paired again.')) return;
    this.busy = true;
    try { await this.api('remove_all', { confirm: true }); await this.refresh(); } catch (e) { this.toast(e.message); }
    this.busy = false;
  },
});

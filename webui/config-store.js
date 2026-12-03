// Config-screen schema for A0 Pocket. Loaded by webui/config.html as a module, so no JS string has
// to live inside an HTML attribute. Keep keys double-quoted (k: "...") so they match
// default_config.yaml.

import { createStore } from "/js/AlpineStore.js";

export const store = createStore("a0pocketCfg", {
  sections: [
    {
      title: "A0 Pocket",
      desc: "Pair and remove phones from the A0 Pocket page in the Plugins list.",
      fields: [
        {
          k: "delete_data_on_uninstall",
          t: "bool",
          lbl: "Delete my data when the plugin is removed",
          h: "Off: paired phones, their what-is-new lists and uploaded files are kept, so an update (remove, then install) keeps every phone paired. On: removing the plugin deletes all of it.",
          safety: true,
        },
      ],
    },
  ],

  init() {},
});

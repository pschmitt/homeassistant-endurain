{
  lib,
  buildHomeAssistantComponent,
}:
let
  manifest = lib.importJSON ../custom_components/endurain/manifest.json;
in
buildHomeAssistantComponent {
  owner = "pschmitt";
  domain = "endurain";
  inherit (manifest) version;

  src = lib.fileset.toSource {
    root = ../.;
    fileset = ../custom_components;
  };

  meta = {
    description = "Home Assistant custom component: Endurain";
    homepage = "https://github.com/pschmitt/homeassistant-endurain";
    changelog = "https://github.com/pschmitt/homeassistant-endurain/releases";
    license = lib.licenses.gpl3Only;
    platforms = lib.platforms.linux;
  };
}

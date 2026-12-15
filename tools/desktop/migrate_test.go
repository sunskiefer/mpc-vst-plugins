package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

// The installer carries a copy of tools/vst2_migrate.sh (go:embed cannot reach outside this folder): it must stay the same file.
func TestEmbeddedMigrateScriptMatchesTheTool(t *testing.T) {
	b, err := os.ReadFile("../vst2_migrate.sh")
	if err != nil {
		t.Fatal(err)
	}
	if string(b) != vst2MigrateSh {
		t.Fatal("tools/desktop/vst2_migrate.sh differs from tools/vst2_migrate.sh: copy it again (cp ../vst2_migrate.sh .)")
	}
}

func TestMigrateCommand(t *testing.T) {
	if c := migrateCommand(false); c != "sh -s" || strings.Contains(c, "systemctl") {
		t.Fatalf("a check must not stop MPC: %q", c)
	}
	c := migrateCommand(true)
	stop, run, start := strings.Index(c, "systemctl stop"), strings.Index(c, "--apply"), strings.Index(c, "systemctl start")
	if stop < 0 || run < stop || start < run {
		t.Fatalf("a move stops MPC, copies, then starts MPC: %q", c)
	}
	if !strings.Contains(c, "inmusic-mpc") {
		t.Fatal("the service is picked as the installer does (acvs, else inmusic-mpc)")
	}
}

// plugin-manager #81: on 3.10.1 "<drive>/VST2 Plugins" is itself a content location. The skin just installed there must stay,
// while an old Synths-era copy of the same folder is still set aside.
func TestMigrateKeepsTheFreshSkinWhenVst2PluginsIsALocation(t *testing.T) {
	root := t.TempDir()
	w := func(path, body string) {
		p := filepath.Join(root, path)
		if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(p, []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	w("data/Settings/MPC/MPC.settings", `<PROPERTIES>
  <VALUE name="Enhancements.VST2Support" val="1"/>
  <VALUE name="SynthContentLocations"><SynthContentLocations>
    <Location>/media/BANK/Synths</Location>
    <Location>/media/BANK/VST2 Plugins</Location>
  </SynthContentLocations></VALUE>
</PROPERTIES>
`)
	const f = "acme - VST - Brick"
	plugin := `{"name": "Brick", "uid": "0x42726b31", "file32": "brick.so", "file64": "brick.so"}`
	w("media/BANK/VST2 Plugins/"+f+"/plugin.json", plugin)
	w("media/BANK/VST2 Plugins/"+f+"/brick.so", "so")
	w("media/BANK/VST2 Plugins/"+f+"/Plugin Skins/TUI.json", "new")
	w("media/BANK/Synths/"+f+"/Plugin Skins/TUI.json", "old")
	w("media/BANK/Synths/"+f+"/brick.so", "so")

	cmd := exec.Command("sh", "../vst2_migrate.sh", "--json", "/media/BANK/VST2 Plugins/"+f)
	cmd.Env = append(os.Environ(), "ROOT="+root, "ARCH=aarch64")
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("%v\n%s", err, out)
	}
	if _, err := os.Stat(filepath.Join(root, "media/BANK/VST2 Plugins", f, "Plugin Skins/TUI.json")); err != nil {
		t.Fatal("the skin just installed in VST2 Plugins was set aside")
	}
	if _, err := os.Stat(filepath.Join(root, "media/BANK/VST2 Plugins", f, "Plugin Skins.vst2-moved")); err == nil {
		t.Fatal("the VST2 copy got a Plugin Skins.vst2-moved")
	}
	if _, err := os.Stat(filepath.Join(root, "media/BANK/Synths", f, "Plugin Skins.vst2-moved/TUI.json")); err != nil {
		t.Fatal("the old Synths-era skin was not set aside")
	}
}

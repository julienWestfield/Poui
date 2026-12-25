// First-login layout: a slim bar across the top and a floating dock below.
// Properties that a given Plasma version lacks are skipped, not fatal.
function set(obj, prop, value) { try { obj[prop] = value; } catch (e) { print("skip " + prop + ": " + e); } }
function add(panel, id) { try { return panel.addWidget(id); } catch (e) { print("skip " + id + ": " + e); return null; } }

// ---- Top bar: menu button, the active app's menus, status icons, clock ----
var bar = new Panel;
bar.location = "top";
bar.height = 2 * Math.ceil(gridUnit * 1.55 / 2);
set(bar, "floating", false);
set(bar, "opacity", "translucent");

var menu = add(bar, "org.kde.plasma.kickoff");
if (menu) {
    menu.currentConfigGroup = ["General"];
    menu.writeConfig("icon", "distro-logo");
    menu.writeConfig("favoritesPortedToKAstats", true);
}
add(bar, "org.kde.plasma.appmenu");
add(bar, "org.kde.plasma.panelspacer");
add(bar, "org.kde.plasma.systemtray");
var clock = add(bar, "org.kde.plasma.digitalclock");
if (clock) {
    clock.currentConfigGroup = ["Appearance"];
    clock.writeConfig("showDate", true);
    clock.writeConfig("dateDisplayFormat", 1);          // date beside the time
    clock.writeConfig("dateFormat", "custom");
    clock.writeConfig("customDateFormat", "ddd d MMM");
}

// ---- Dock: centred, floating, shrinks to fit, hides behind windows ----
var dock = new Panel;
dock.location = "bottom";
dock.height = 2 * Math.ceil(gridUnit * 3.4 / 2);
dock.alignment = "center";
if (dock.lengthMode === undefined) {        // Plasma 5
    dock.minimumLength = gridUnit * 10;
    dock.maximumLength = gridUnit * 60;
} else {
    dock.lengthMode = "fit";
}
set(dock, "floating", true);
set(dock, "hiding", "dodgewindows");
set(dock, "opacity", "translucent");

var tasks = add(dock, "org.kde.plasma.icontasks");
if (tasks) {
    tasks.currentConfigGroup = ["General"];
    tasks.writeConfig("launchers", [
        "applications:org.kde.dolphin.desktop",
        "applications:firefox.desktop",
        "applications:org.desktopai.Assistant.desktop",
        "applications:org.kde.kate.desktop",
        "applications:org.kde.gwenview.desktop",
        "applications:org.kde.konsole.desktop",
        "applications:org.kde.discover.desktop",
        "applications:systemsettings.desktop"
    ]);
    tasks.writeConfig("maxStripes", 1);
    tasks.writeConfig("iconSpacing", 1);
}
add(dock, "org.kde.plasma.trash");

// ---- Wallpaper on every screen ----
var all = desktops();
for (var i = 0; i < all.length; i++) {
    all[i].wallpaperPlugin = "org.kde.image";
    all[i].currentConfigGroup = ["Wallpaper", "org.kde.image", "General"];
    all[i].writeConfig("Image", "file:///usr/share/wallpapers/PouiNight/");
}

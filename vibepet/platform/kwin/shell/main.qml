// KWin script, window management only: keeps VibePet out of the taskbar and pager and on all virtual desktops.
import QtQuick
import org.kde.kwin

Item {
    function fix(w) {
        if (!w || String(w.resourceClass) !== "vibepet") return;
        w.skipTaskbar = true;
        w.skipPager = true;
        w.skipSwitcher = true;
        w.onAllDesktops = true;
        w.keepAbove = true;
    }
    Component.onCompleted: {
        for (var i = 0; i < Workspace.windows.length; i++) fix(Workspace.windows[i]);
        Workspace.windowAdded.connect(fix);
    }
}

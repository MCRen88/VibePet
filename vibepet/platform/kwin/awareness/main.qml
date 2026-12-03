// KWin script for VibePet (loaded by vibepet/platform/linux_kde.py through org.kde.kwin.Scripting).
// Privacy: only the cursor position, window CLASS (never title) and fullscreen flag leave KWin.
import QtQuick
import org.kde.kwin

Item {
    property int lastX: -1
    property int lastY: -1
    property string lastCls: ""
    property bool lastFs: false
    property double lastSent: 0

    DBusCall {
        id: report
        service: "org.vibepet.Companion"
        path: "/Awareness"
        dbusInterface: "org.vibepet.Awareness"
        method: "Report"
    }

    Timer {
        interval: 200; running: true; repeat: true
        onTriggered: {
            var w = Workspace.activeWindow;
            var cls = w ? String(w.resourceClass) : "";
            var fs = w ? Boolean(w.fullScreen) : false;
            var x = Math.round(Workspace.cursorPos.x);
            var y = Math.round(Workspace.cursorPos.y);
            var now = Date.now();
            if (x === lastX && y === lastY && cls === lastCls && fs === lastFs && now - lastSent < 1000) return;
            lastX = x; lastY = y; lastCls = cls; lastFs = fs; lastSent = now;
            report.arguments = [x, y, cls, fs,
                                Math.round(Workspace.virtualScreenSize.width), Math.round(Workspace.virtualScreenSize.height)];
            report.call();
        }
    }
}

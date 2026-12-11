import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var view
    readonly property var source: view.camera
    signal done()
    onVisibleChanged: if (!visible && source && source.live) source.freeze()
    spacing: 4
    component Action: PadButton {
        Layout.minimumHeight: 29
        Layout.maximumHeight: 45
    }
    component Hint: Text {
        Layout.fillWidth: true
        font.pixelSize: 12
        color: "#b5cce2"
        wrapMode: Text.Wrap
        maximumLineCount: 2
        elide: Text.ElideRight
    }
    TextField {
        id: device
        Layout.fillWidth: true
        Layout.preferredHeight: 32
        text: "/dev/video0"
        font.pixelSize: 13
        selectByMouse: true
        color: "white"
        background: Rectangle { color: "#253345"; radius: 6 }
        onTextEdited: if (panel.source.available) panel.source.clear()
        enabled: !panel.source.busy
    }
    RowLayout {
        Action {
            text: "Snap"
            ink: "#65e1ca"
            enabled: !panel.source.busy
            onClicked: panel.source.capture(device.text)
        }
        Action {
            text: panel.source.live ? "Freeze" : "Live"
            enabled: panel.source.live || !panel.source.busy
            ink: panel.source.live ? "#ffc582" : "#65e1ca"
            onClicked: panel.source.live ? panel.source.freeze() : panel.source.watch(device.text)
        }
        Action {
            text: "Photo"
            enabled: !panel.source.busy
            onClicked: panel.source.choose()
        }
    }
    Hint { text: panel.source.message; color: "#65e1ca" }
    Hint {
        visible: panel.source.calibrated
        text: "ΔX " + panel.view.offset.x.toFixed(2) + "   ΔY " + panel.view.offset.y.toFixed(2)
        color: panel.view.audit.outside ? "#ffc582" : "#b5cce2"
    }
    RowLayout {
        Action {
            text: "Corners"
            enabled: panel.source.available && !panel.source.busy
            onClicked: panel.source.restart()
        }
        Action {
            text: "Reset XY"
            enabled: panel.view.audit.peak !== undefined
            onClicked: panel.view.resetPlacement()
        }
    }
    RowLayout {
        Action {
            text: "Clear"
            enabled: panel.source.available && !panel.source.busy
            onClicked: panel.source.clear()
        }
        Action { text: "Done"; onClicked: panel.done() }
    }
}

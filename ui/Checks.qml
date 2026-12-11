import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: panel
    required property var status
    required property var job
    required property bool confirmed
    property var head: heads.profiles[heads.active] || ({})
    readonly property var hw: status.hardware || ({})
    readonly property var values: status.settings || ({})
    readonly property bool connected: !!status.connected
    readonly property bool hasScale: values["$30"] > 0 && values["$31"] === 0
    readonly property bool hasFile: job.peak !== undefined
    readonly property color warn: "#ffc582"
    readonly property color normal: "#d6e4f4"
    color: "#162434"
    radius: 10
    border.color: "#36506b"

    function inputState(pin) {
        if (!connected || !status.state) return "Unknown"
        if ((status.pins || "").includes(pin)) return "Asserted"
        return (hw.signals || "").includes(pin) ? "Not asserted" : "Unavailable"
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 6
        Text {
            text: panel.hw.fanBench ? "FAN2 bench · PF6 PWM · Beam state unknown"
                                    : "App output disabled  ·  Beam state unknown"
            color: panel.warn
            font.bold: true
        }
        ListView {
            id: checks
            Layout.fillHeight: true
            Layout.fillWidth: true
            clip: true
            spacing: 3
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AlwaysOn }
            property var rows: [
                ["Adapter", "NEJE · 12 V · TTL/PWM"],
                ["Head", (panel.head.name || "Unknown") + " · " + (panel.head.watts || "—") + " W"],
                ["Mounted head", panel.confirmed ? "Operator confirmed" : "Unconfirmed", !panel.confirmed],
                ["Controller", panel.status.motionFault || panel.status.state || "Offline", !!panel.status.motionFault],
                ["Door input", panel.inputState("D"), panel.inputState("D") !== "Not asserted"],
                ["E-stop input", panel.inputState("E"), panel.inputState("E") !== "Not asserted"],
                ["Variable output", !panel.connected ? "Unknown" : panel.hw.variable ? "Advertised" : "Unavailable"],
                ["Spindle report", panel.status.accessories == null ? "Unknown" :
                    /[SC]/.test(panel.status.accessories) ? "On" : "Off"],
                ["Laser mode · $32", panel.values["$32"] === undefined ? "Unknown" :
                    panel.values["$32"] === 1 ? "Enabled" : "Disabled", panel.values["$32"] !== 1],
                ["S range · $31–$30", (panel.values["$31"] ?? "—") + " – " + (panel.values["$30"] ?? "—"), !panel.hasScale],
                ["File mode", !panel.hasFile ? "No valid preview" : panel.job.constant ?
                    (panel.job.dynamic ? "M3 + M4" : "M3") : panel.job.dynamic ? "M4" : "None"],
                ["Peak S command", panel.hasFile ? String(panel.job.peak) : "—"],
                ["Power scale", !panel.hasFile || !panel.hasScale ? "Unknown" :
                    panel.job.peak > panel.values["$30"] ? "Exceeds $30" :
                    (100 * panel.job.peak / panel.values["$30"]).toFixed(1) + "% of $30",
                    panel.hasFile && panel.job.peak > panel.values["$30"]],
                ["Final command state", !panel.hasFile ? "—" : panel.job.enabled ? "Missing M5 or program end" : "Disabled", panel.job.enabled],
                ["XY travel", !panel.hasFile ? "—" : panel.job.outside ? "Outside assumed bed" : "Within assumed bed", panel.job.outside]
            ]
            model: rows.length
            delegate: Rectangle {
                required property int index
                readonly property var modelData: checks.rows[index]
                width: checks.width - 10
                height: 30
                radius: 5
                color: "#203246"
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 6
                    Text { text: modelData[0]; color: "#afc6da"; font.pixelSize: 13 }
                    Text {
                        Layout.fillWidth: true
                        text: modelData[1]
                        color: modelData[2] ? panel.warn : panel.normal
                        elide: Text.ElideRight
                        horizontalAlignment: Text.AlignRight
                        font.pixelSize: 13
                    }
                }
            }
        }
        PadButton {
            text: panel.status.pending ? "Controller busy" : "Read controller settings"
            Layout.maximumHeight: 40
            enabled: panel.connected && !panel.status.pending && panel.status.state === "Idle"
            ink: "#65e1ca"
            onClicked: machine.send(["settings"])
        }
    }
}

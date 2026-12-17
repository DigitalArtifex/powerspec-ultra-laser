import QtQuick
import QtQuick.Window
import PowerSpec 1.0
import QtQuick.Controls.Basic
import QtQuick.Layouts

ApplicationWindow {
    id: root
    visible: true
    title: kioskMode ? "" : "PowerSpec Laser"
    flags: kioskMode ? (Qt.Window | Qt.FramelessWindowHint) : Qt.Window
    width: Math.min(860, Screen.width)
    height: Math.min(520, Screen.height)
    minimumWidth: 480
    minimumHeight: 320
    color: "#0e151f"
    readonly property bool compact: width < 680 || height < 430
    readonly property int gap: compact ? 5 : 10
    readonly property color mint: "#65e1ca"
    readonly property var travel: machine.profile.travel || [200, 148, 150]
    readonly property var dataNow: machine.status
    readonly property bool online: !!dataNow.connected
    readonly property string mode: online ? (dataNow.state || "Waiting") : "Offline"
    readonly property bool free: online && !dataNow.motionFault && !machine.busy && !dataNow.pending
    readonly property bool canHome: free && (mode === "Idle" || mode === "Alarm")
    readonly property var pos: dataNow.MPos || dataNow.WPos || []
    property real stepSize: 1
    property int speed: 60
    property bool cameraPanel: false
    property int page: initialFile.length > 0 ? 1 : 0
    property string fault: ""

    Connections {
        target: machine
        function onMessage(text) { root.fault = text }
    }
    onCanHomeChanged: if (!canHome && homePopup.opened) homePopup.close()

    component Caption: Text {
        color: "#a6bad0"
        font.pixelSize: compact ? 12 : 15
        verticalAlignment: Text.AlignVCenter
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: compact ? 6 : 14
        spacing: gap
        ColumnLayout {
            Layout.preferredWidth: compact ? 72 : 94
            Layout.maximumWidth: compact ? 72 : 94
            Layout.fillHeight: true
            spacing: gap
            Caption {
                Layout.fillWidth: true
                text: compact ? "PS" : "PowerSpec"
                color: "white"
                font.bold: true
                font.pixelSize: compact ? 17 : 19
                horizontalAlignment: Text.AlignHCenter
            }
            PadButton {
                Layout.fillHeight: false
                Layout.preferredHeight: compact ? 40 : 48
                text: "Control"
                fill: root.page === 0 ? "#214a4d" : "#253345"
                ink: root.page === 0 ? mint : "white"
                onClicked: root.page = 0
            }
            PadButton {
                Layout.fillHeight: false
                Layout.preferredHeight: compact ? 40 : 48
                text: "Job"
                fill: root.page === 1 ? "#214a4d" : "#253345"
                ink: root.page === 1 ? mint : "white"
                onClicked: root.page = 1
            }
            PadButton {
                Layout.fillHeight: false
                Layout.preferredHeight: compact ? 40 : 48
                text: "Focus"
                fill: root.page === 2 ? "#214a4d" : "#253345"
                ink: root.page === 2 ? mint : "white"
                onClicked: root.page = 2
            }
            PadButton {
                Layout.fillHeight: false
                Layout.preferredHeight: compact ? 40 : 48
                text: "Checks"
                fill: root.page === 3 ? "#214a4d" : "#253345"
                ink: root.page === 3 ? mint : "white"
                onClicked: root.page = 3
            }
            Item { Layout.fillHeight: true }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: gap
            RowLayout {
                Layout.fillWidth: true
                Caption {
                    text: ["Control", "Job", "Focus", "Checks"][root.page]
                    font.bold: true
                    font.pixelSize: compact ? 17 : 23
                    color: "white"
                }
                Item { Layout.fillWidth: true }
            Caption { visible: !compact; text: dataNow.feed === undefined ? "" : dataNow.feed + " mm/min" }
            Rectangle {
                width: 9
                height: 9
                radius: 5
                color: mode === "Idle" ? mint : online ? "#ffbe70" : "#ed8585"
            }
            PadButton {
                Layout.maximumHeight: compact ? 32 : 40
                Layout.preferredWidth: compact ? 87 : 162
                Layout.maximumWidth: compact ? 87 : 162
                enabled: !endpoint.kiosk && !machine.busy
                text: (endpoint.host ? "SSH " : "") + mode
                clip: true
                onClicked: connection.open()
            }
        }
        Checks {
            id: checks
            visible: root.page === 3
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: 300
            status: dataNow
            job: pathView.audit
            confirmed: focusPage.verified
        }
        Focus {
            travelZ: root.travel[2]
            id: focusPage
            visible: root.page === 2
            Layout.fillWidth: true
            Layout.fillHeight: true
            machineZ: online && dataNow.MPos ? dataNow.MPos[2] : NaN
        }
        RowLayout {
            visible: root.page === 1
            Layout.fillHeight: true
            spacing: gap
            ToolpathView {
                bedSize: Qt.size(root.travel[0], root.travel[1])
                id: pathView
                Layout.fillHeight: true
                Layout.fillWidth: true
                camera.plane: focusPage.objectHeight
                overlay: cameraPanel || camera.calibrated && !fitJob
                Component.onCompleted: if (initialFile.length) openFile(initialFile)
                MouseArea {
                    anchors.fill: parent
                    enabled: root.cameraPanel && pathView.camera.available && !pathView.camera.busy
                    property point previous
                    property bool moving
                    onPressed: mouse => {
                        moving = pathView.camera.calibrated
                        previous = Qt.point(mouse.x, mouse.y)
                    }
                    onPositionChanged: mouse => {
                        if (!pressed || !moving) return
                        pathView.moveBy(mouse.x - previous.x, mouse.y - previous.y)
                        previous = Qt.point(mouse.x, mouse.y)
                    }
                    onClicked: mouse => {
                        if (!moving) pathView.tap(Qt.point(mouse.x, mouse.y))
                    }
                }
            }
            CameraPanel {
                Layout.preferredWidth: compact ? 170 : 240
                Layout.maximumWidth: compact ? 170 : 240
                visible: root.cameraPanel
                view: pathView
                onDone: root.cameraPanel = false
            }
            ColumnLayout {
                visible: !root.cameraPanel
                Layout.preferredWidth: compact ? 166 : 226
                Layout.maximumWidth: compact ? 166 : 226
                spacing: gap
                PadButton {
                    text: "Import G-code"
                    enabled: !pathView.loading
                    fill: mint
                    ink: "#10242a"
                    onClicked: pathView.choose()
                }
                Caption {
                    Layout.fillWidth: true
                    text: pathView.name || root.travel[0] + " × " + root.travel[1] + " mm"
                    color: "white"
                    elide: Text.ElideMiddle
                }
                Caption {
                    Layout.fillWidth: true
                    text: pathView.summary
                    visible: !!text
                    wrapMode: Text.Wrap
                    maximumLineCount: 3
                    elide: Text.ElideRight
                }
                RowLayout {
                    Caption { text: "● Feed"; color: mint }
                    Caption { text: "● Powered"; color: "#ffbe70" }
                }
                RowLayout {
                    PadButton {
                        text: "Place"
                        enabled: pathView.audit.peak !== undefined
                        onClicked: placement.open()
                    }
                    PadButton {
                    text: "Camera"
                    onClicked: {
                        pathView.fitJob = false
                        root.cameraPanel = true
                    }
                }
                }
                PadButton {
                    text: pathView.travel ? "Hide travel" : "Show travel"
                    onClicked: pathView.travel = !pathView.travel
                }
                PadButton {
                    text: pathView.fitJob ? "Show bed" : "Fit path"
                    onClicked: pathView.fitJob = !pathView.fitJob
                }
            }
        }
        RowLayout {
            visible: root.page === 0
            spacing: gap
            Layout.fillHeight: true
            ColumnLayout {
                spacing: gap
                Layout.preferredWidth: root.width * 0.34
                Layout.maximumWidth: root.width * 0.39
                Layout.fillHeight: true
                Caption { text: (dataNow.WPos && !dataNow.MPos ? "Work" : "Machine") + " · mm" }
                Repeater {
                    model: ["X", "Y", "Z"]
                    Rectangle {
                        required property int index
                        required property string modelData
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        radius: 8
                        color: "#182434"
                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: 8
                            Caption { text: modelData; color: mint; font.bold: true }
                            Text {
                                Layout.fillWidth: true
                                horizontalAlignment: Text.AlignRight
                                text: pos.length > index ? Number(pos[index]).toFixed(3) : "—"
                                font.family: "monospace"
                                font.pixelSize: compact ? 18 : 29
                                fontSizeMode: Text.HorizontalFit
                                color: "#f1f6fc"
                            }
                        }
                    }
                }
                Caption {
                    text: "Endstops   " + (online && dataNow.state ? (dataNow.pins || "—") : "…")
                    color: dataNow.pins ? "#ffbe70" : "#a6bad0"
                }
            }
            GridLayout {
                columns: 4
                columnSpacing: gap
                rowSpacing: gap
                Layout.fillWidth: true
                Layout.fillHeight: true
                Repeater {
                    model: ["", "Y+", "", "Z+", "X−", "Home", "X+", "", "", "Y−", "", "Z−"]
                    PadButton {
                        required property string modelData
                        readonly property bool home: modelData === "Home"
                        text: modelData
                        opacity: !text ? 0 : enabled ? 1 : 0.48
                        enabled: !!text && (home ? canHome : free && mode === "Idle")
                        fill: home ? "#214a4d" : "#28394d"
                        ink: home ? mint : "white"
                        onClicked: {
                            if (home) {
                                homePopup.open()
                                return
                            }
                            const amount = text.endsWith("+") ? stepSize : -stepSize
                            machine.send(["jog", text[0], String(amount), String(speed)])
                        }
                    }
                }
            }
        }
        RowLayout {
            visible: root.page === 0
            Layout.preferredHeight: compact ? 38 : 48
            Layout.fillWidth: true
            spacing: gap
            Caption { text: "mm" }
            Repeater {
                model: [0.1, 1, 5, 10]
                PadButton {
                    required property real modelData
                    text: String(modelData)
                    fill: stepSize === modelData ? mint : "#253345"
                    ink: stepSize === modelData ? "#10242a" : "white"
                    onClicked: stepSize = modelData
                }
            }
            Caption { text: "mm/min" }
            Repeater {
                model: [30, 60, 120]
                PadButton {
                    required property int modelData
                    text: String(modelData)
                    fill: speed === modelData ? mint : "#253345"
                    ink: speed === modelData ? "#10242a" : "white"
                    onClicked: speed = modelData
                }
            }
        }
        RowLayout {
            Layout.preferredHeight: compact ? 40 : 54
            Layout.maximumHeight: root.page === 0 ? (compact ? 60 : 94) : (compact ? 40 : 54)
            spacing: gap
            PadButton { text: "Hold"; enabled: online; onClicked: machine.send(["hold"]) }
            PadButton { text: "Resume"; enabled: !dataNow.motionFault && mode === "Hold:0"; onClicked: machine.send(["resume"]) }
            PadButton { text: "Cancel jog"; enabled: online; onClicked: machine.send(["cancel"]) }
            PadButton {
                text: "Reset"
                enabled: online
                fill: "#592934"
                ink: "#ffb0b6"
                onClicked: machine.send(["reset"])
            }
        }
        RowLayout {
            Caption {
                Layout.fillWidth: true
                text: endpoint.problem || dataNow.problem || dataNow.motionFault || fault || dataNow.event || ""
                color: "#ffc582"
                elide: Text.ElideRight
            }
            Caption { text: "v1.3" }
        }
        }
    }

    Popup {
        id: homePopup
        anchors.centerIn: parent
        modal: true
        width: 340
        height: 166
        padding: 16
        background: Rectangle { color: "#182434"; radius: 12; border.color: "#466077" }
        ColumnLayout {
            anchors.fill: parent
            Caption { text: "Home axis"; color: "white"; font.pixelSize: 18 }
            RowLayout {
                Repeater {
                    model: ["X", "Y", "Z", "All"]
                    PadButton {
                        required property string modelData
                        text: modelData
                        enabled: canHome
                        onClicked: {
                            homePopup.close()
                            machine.send(text === "All" ? ["home"] : ["home", text])
                        }
                    }
                }
            }
            PadButton { text: "Cancel"; onClicked: homePopup.close() }
        }
    }

    Popup {
        id: placement
        anchors.centerIn: parent
        modal: true
        width: 320
        height: 260
        background: Rectangle { color: "#182434"; radius: 10 }
        onOpened: sync()
        function sync() {
            dx.text = pathView.offset.x.toFixed(3)
            dy.text = pathView.offset.y.toFixed(3)
        }
        component Distance: TextField {
            Layout.fillWidth: true
            validator: DoubleValidator { bottom: -10000; top: 10000; decimals: 3; locale: "C"; notation: DoubleValidator.StandardNotation }
            selectByMouse: true
            inputMethodHints: Qt.ImhFormattedNumbersOnly
        }
        ColumnLayout {
            anchors.fill: parent
            PadButton {
                text: "Export placed copy"
                enabled: dx.text === pathView.offset.x.toFixed(3) && dy.text === pathView.offset.y.toFixed(3)
                onClicked: { placement.close(); root.fault = pathView.exportCopy() }
            }
            Caption { text: "Design offset · mm" }
            RowLayout {
                Caption { text: "ΔX" }
                Distance { id: dx }
                Caption { text: "ΔY" }
                Distance { id: dy }
            }
            RowLayout {
                PadButton { text: "Center"; onClicked: { pathView.centerDesign(); placement.sync() } }
                PadButton { text: "Reset"; onClicked: { pathView.resetPlacement(); placement.sync() } }
            }
            RowLayout {
                PadButton { text: "Close"; onClicked: placement.close() }
                PadButton {
                    text: "Apply"
                    ink: root.mint
                    enabled: dx.acceptableInput && dy.acceptableInput && isFinite(Number(dx.text)) && isFinite(Number(dy.text))
                    onClicked: { pathView.setOffset(Number(dx.text),Number(dy.text)); placement.sync() }
                }
            }
        }
    }

    Popup {
        id: connection
        anchors.centerIn: parent
        width: Math.min(root.width-30,410)
        height: 244
        modal: true
        background: Rectangle { color: "#182434"; radius: 12 }
        onOpened: { host.text=endpoint.host; port.text=endpoint.port.toString(); issue.text="" }
        ColumnLayout {
            anchors.fill: parent
            Caption { text: "Controller · " + (endpoint.host || "Local"); Layout.fillWidth: true; elide: Text.ElideRight }
            RowLayout {
                TextField { id: host; placeholderText: "user@host"; Layout.fillWidth: true; selectByMouse: true }
                TextField { id: port; Layout.preferredWidth: 75; validator: IntValidator {bottom:1;top:65535} }
            }
            Caption {
                id: issue
                Layout.fillWidth: true
                color: "#ffbe70"
                visible: !!text
            }
            Caption {
                text: endpoint.problem || dataNow.problem || ""
                wrapMode: Text.WrapAnywhere
                Layout.fillWidth: true
                maximumLineCount: 4
                elide: Text.ElideRight
            }
            RowLayout {
                PadButton { text:"Local"; onClicked: { endpoint.select("",22); connection.close() } }
                PadButton {
                    text: "SSH"
                    ink: root.mint
                    enabled: !!host.text.trim() && port.acceptableInput
                    onClicked: {
                        if (endpoint.select(host.text,Number(port.text))) connection.close()
                        else issue.text="Check SSH user, host and port"
                    }
                }
                PadButton { text:"Close"; onClicked:connection.close() }
            }
        }
    }
}

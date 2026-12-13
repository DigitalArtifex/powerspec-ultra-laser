import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: panel
    property real travelZ: 150
    property real machineZ
    readonly property real objectHeight: heightField.acceptableInput ? Number(heightField.text) : -1
    property bool editing: false
    property int editIndex: -1
    property var draft: ({})
    property bool verified: false
    readonly property var head: heads.profiles[heads.active] || ({})
    readonly property var fields: [
        ["name", "Name"], ["type", "Head type"], ["watts", "Optical power · W"],
        ["wavelength", "Wavelength · nm"], ["focal", "Focal length · mm"],
        ["working", "Working distance · mm"], ["gap", "Empty bed gap · mm"],
        ["reference", "Reference machine Z · mm"], ["z", "Z correction · mm"],
        ["x", "Mount X · mm"], ["y", "Mount Y · mm"]
    ]
    readonly property var result: {
        const profile = head
        if (!heightField.acceptableInput || !offsetField.acceptableInput)
            return {error: "Check height and offset"}
        return heads.calculate(Number(heightField.text), Number(offsetField.text))
    }
    function edit(copy, fresh) {
        editIndex = copy || fresh ? -1 : heads.active
        draft = fresh ? {} : Object.assign({}, head)
        if (copy) draft.name += " copy"
        editing = true
        form.contentY = 0
    }
    Connections {
        target: heads
        function onChanged() { panel.verified = false }
    }
    component LabelText: Text {
        color: "#bbcee2"
        font.pixelSize: panel.width < 600 ? 12 : 15
        elide: Text.ElideRight
    }
    component Field: TextField {
        Layout.fillWidth: true
        Layout.preferredHeight: 36
        Layout.minimumWidth: 30
        color: "white"
        selectByMouse: true
        font.pixelSize: 15
        background: Rectangle {
            color: "#213044"
            radius: 6
            border.color: parent.activeFocus ? "#65e1ca" : "#354860"
        }
    }
    component Action: PadButton {
        Layout.maximumHeight: 44
        Layout.minimumHeight: 32
    }
    RowLayout {
        visible: !panel.editing
        ComboBox {
            palette.button: "#253345"
            palette.buttonText: "#edf3fc"
            palette.window: "#253345"
            palette.text: "#edf3fc"
            palette.base: "#253345"
            Layout.fillWidth: true
            Layout.minimumWidth: 60
            Layout.preferredHeight: 36
            model: heads.profiles
            textRole: "name"
            currentIndex: heads.active
            onActivated: index => heads.select(index)
        }
        Action { text: "Edit"; enabled: heads.active >= 0; onClicked: panel.edit(false, false) }
        Action { text: "New"; onClicked: panel.edit(false, true) }
        Action { text: "Copy"; enabled: heads.active >= 0; onClicked: panel.edit(true, false) }
    }
    RowLayout {
        visible: !panel.editing
        Layout.fillHeight: true
        ColumnLayout {
            Layout.maximumWidth: panel.width * 0.43
            LabelText { text: "Object height · mm" }
            Field {
                id: heightField
                text: "0"
                validator: DoubleValidator { bottom: 0; top: panel.travelZ; locale: "C"; notation: DoubleValidator.StandardNotation }
            }
            LabelText { text: "Focus offset · mm" }
            Field {
                id: offsetField
                text: "0"
                validator: DoubleValidator { bottom: -panel.travelZ; top: panel.travelZ; locale: "C"; notation: DoubleValidator.StandardNotation }
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            LabelText {
                Layout.fillWidth: true
                text: (panel.head.type || "") + " · " + (panel.head.watts || "—") + " W"
            }
            LabelText {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                maximumLineCount: 2
                color: panel.result.error ? "#ffbe70" : "#65e1ca"
                text: panel.result.error || ("Target Z   " + panel.result.target.toFixed(3) + " mm")
                font.bold: true
            }
            LabelText {
                visible: !panel.result.error
                text: "Gap " + Number(panel.result.distance).toFixed(2) + " mm"
                    + (isFinite(panel.machineZ) ? "   ΔZ " + (panel.result.target-panel.machineZ).toFixed(2) : "")
            }
            Action {
                visible: !panel.result.error
                text: panel.verified ? "Head verified ✓" : "Confirm mounted head"
                ink: "#65e1ca"
                onClicked: panel.verified = !panel.verified
            }
        }
    }
    RowLayout {
        visible: !panel.editing
        Action { text: "Import"; onClicked: heads.importFile() }
        Action { text: "Export"; enabled: heads.active >= 0; onClicked: heads.exportFile() }
        Action { text: "Remove"; enabled: heads.profiles.length > 1; onClicked: confirm.open() }
    }
    Flickable {
        id: form
        Layout.preferredHeight: 240
        visible: panel.editing
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        contentWidth: width
        contentHeight: grid.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        GridLayout {
            id: grid
            width: parent.width - 14
            columns: 2
            Repeater {
                model: panel.editing ? panel.fields : []
                ColumnLayout {
                    required property var modelData
                    readonly property string key: modelData[0]
                    readonly property bool numeric: key !== "name" && key !== "type"
                    Layout.preferredWidth: grid.width / 2 - 6
                    LabelText { text: parent.modelData[1] }
                    Field {
                        text: panel.draft[parent.key] ?? ""
                        inputMethodHints: parent.numeric ? Qt.ImhFormattedNumbersOnly : Qt.ImhNone
                        onTextEdited: {
                            if (parent.numeric && !text.trim())
                                delete panel.draft[parent.key]
                            else
                                panel.draft[parent.key] = parent.numeric ? Number(text) : text
                        }
                    }
                }
            }
        }
    }
    RowLayout {
        visible: panel.editing
        Action { text: "Cancel"; onClicked: panel.editing = false }
        Action {
            text: "Save and select"
            ink: "#65e1ca"
            onClicked: if (heads.save(panel.editIndex, panel.draft)) panel.editing = false
        }
    }
    LabelText {
        visible: !!heads.error
        Layout.fillWidth: true
        text: heads.error
        color: "#ffbe70"
    }
    Dialog {
        id: confirm
        anchors.centerIn: parent
        modal: true
        title: "Remove active head?"
        standardButtons: Dialog.Yes | Dialog.No
        onAccepted: heads.remove(heads.active)
    }
}

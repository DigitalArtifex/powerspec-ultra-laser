import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Button {
    id: button
    property color fill: "#253345"
    property color ink: "#edf3fc"
    Layout.fillWidth: true
    Layout.fillHeight: true
    implicitWidth: 40
    implicitHeight: 36
    opacity: enabled ? 1 : 0.48
    focusPolicy: Qt.TabFocus
    background: Rectangle {
        radius: 8
        color: button.down ? Qt.lighter(button.fill, 1.5)
                          : button.hovered ? Qt.lighter(button.fill, 1.16) : button.fill
        border.width: button.visualFocus ? 2 : 0
        border.color: "white"
    }
    contentItem: Text {
        text: button.text
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        font.pixelSize: button.height >= 52 ? 17 : 14
        font.weight: Font.DemiBold
        color: button.ink
    }
}

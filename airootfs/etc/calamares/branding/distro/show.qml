import QtQuick 2.15
import calamares.slideshow 1.0

Presentation {
    id: presentation
    function onActivate() { timer.running = true }
    function onLeave() { timer.running = false }
    Timer { id: timer; interval: 9000; repeat: true; onTriggered: presentation.goToNextSlide() }

    component Page: Slide {
        property string heading
        property string body
        Rectangle { anchors.fill: parent; color: "#F3F6F6" }
        Column {
            anchors.centerIn: parent
            width: parent.width * 0.7
            spacing: 14
            Image { source: "logo.svg"; sourceSize.width: 84; anchors.horizontalCenter: parent.horizontalCenter }
            Text { text: heading; width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; font.pixelSize: 26; font.bold: true; color: "#17324A" }
            Text { text: body; width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; font.pixelSize: 16; color: "#3E5563" }
        }
    }
    Page { heading: "Ask for anything"; body: "Press Super + Shift + Space to open the assistant. It runs on this computer, and it asks before it changes anything." }
    Page { heading: "Find and open anything"; body: "Press Super + Space, then type the name of an app or file." }
    Page { heading: "Help in the terminal"; body: "Type ai and then what you want, in plain English. You see each command before it runs." }
}

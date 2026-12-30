import QtQuick
import "../design"
import "../client"

Item {
    id: p
    signal back()
    property var tasks: []
    property var people: []
    property var forWhom: null          // who the next new task is for: a user id, or null for anyone
    property string filter: "all"       // all | me
    property var editing: null          // the task whose person is being chosen
    property string problem: ""
    readonly property var shown: tasks.filter(function(t) { return p.filter === "all" || (Api.me && t.assigned_to === Api.me.id) })
    function load() { Api.get("/tasks", function(ok, d) { if (ok) p.tasks = d }) }
    function loadPeople() { Api.get("/users", function(ok, d) { if (ok) p.people = d }) }
    function person(id) { return people.filter(function(u) { return u.id === id })[0] || null }
    function assign(t, id) {
        Api.patch("/tasks/" + t.id, { assigned_to: id }, function(ok, d) { p.problem = ok ? "" : d.detail; p.load() })
    }
    Component.onCompleted: { load(); loadPeople() }
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("pim.task") === 0) p.load() } }

    // A person as a circle with their initial
    component Face: Rectangle {
        property var who: null
        readonly property var tones: ["#5B8DEF", "#E8795A", "#3FAE7A", "#B07BE0", "#D9A22B", "#D45C8A"]
        width: 36; height: 36; radius: 18
        color: who ? tones[who.id % tones.length] : "transparent"
        border.width: who ? 0 : 1.5; border.color: Theme.textSecondary
        CText { anchors.centerIn: parent; visible: !!parent.who; text: parent.who ? parent.who.name.charAt(0).toUpperCase() : ""; color: "#FFFFFF"; font.weight: Font.Medium }
        Icon { anchors.centerIn: parent; visible: !parent.who; name: "user"; size: 18; opacity: 0.7 }
    }

    Rectangle { anchors.fill: parent; color: Theme.background }
    Column {
        id: top
        anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right
        anchors.margins: Theme.s6; anchors.topMargin: Theme.s3
        spacing: Theme.s3
        PageHeader { app: "cloak.tasks"; title: "Tasks"; subtitle: p.shown.filter(function(t) { return !t.done }).length + " open"; onBack: p.back()
            SegBar { value: p.filter; model: [["all", "Everyone's"], ["me", "Mine"]]; onChosen: (v) => p.filter = v } }
        Row {
            width: parent.width; spacing: Theme.s3
            Field { id: entry; objectName: "taskEntry"; width: parent.width - addBtn.width - Theme.s3
                    placeholderText: p.person(p.forWhom) ? "Add a task for " + p.person(p.forWhom).name : "Add a task"
                    onAccepted: addBtn.clicked() }
            CButton { id: addBtn; icon: "plus"; text: "Add"; kind: "primary"; enabled: entry.text.trim() !== ""
                onClicked: if (entry.text.trim() !== "") Api.post("/tasks", { title: entry.text, assigned_to: p.forWhom }, function(ok, d) {
                    p.problem = ok ? "" : d.detail; if (ok) { entry.text = ""; p.load() } }) }
        }
        Flow { width: parent.width; spacing: Theme.s2; visible: p.people.length > 1
            CText { text: "For"; secondary: true; height: Theme.touchTarget; verticalAlignment: Text.AlignVCenter }
            CButton { text: "Anyone"; kind: p.forWhom === null ? "primary" : "secondary"; onClicked: p.forWhom = null }
            Repeater { model: p.people
                CButton { text: modelData.name; kind: p.forWhom === modelData.id ? "primary" : "secondary"; onClicked: p.forWhom = modelData.id } } }
        CText { visible: p.people.length === 1; role: "small"; secondary: true
                text: "To give tasks to other people, add them in Settings › Household." }
        CText { visible: p.problem !== ""; text: p.problem; role: "small"; color: Theme.warning }
    }
    ListView {
        id: list
        anchors.top: top.bottom; anchors.topMargin: Theme.s4; anchors.bottom: parent.bottom; anchors.bottomMargin: Theme.s5
        anchors.left: parent.left; anchors.leftMargin: Theme.s6; anchors.right: parent.right; anchors.rightMargin: Theme.s6
        clip: true; spacing: Theme.s2; boundsBehavior: Flickable.StopAtBounds
        model: p.shown
        delegate: Rectangle {
            id: row
            readonly property var who: p.person(modelData.assigned_to)
            readonly property color c: Theme.hueFor(modelData.title)
            readonly property bool late: !modelData.done && !!modelData.due_date && modelData.due_date < Api.isoLocal(new Date()).slice(0, 10)
            width: list.width; height: 66; radius: Theme.radiusTile; color: modelData.done ? Theme.card : Theme.mix(Theme.card, c, 0.1); opacity: modelData.done ? 0.6 : 1
            Rectangle { width: 5; height: parent.height - 24; radius: 2.5; x: 8; anchors.verticalCenter: parent.verticalCenter; color: row.c; visible: !modelData.done }
            Rectangle { id: box; x: Theme.s5; anchors.verticalCenter: parent.verticalCenter
                width: 28; height: 28; radius: Theme.buttonShape === "square" ? 4 : 14
                color: modelData.done ? row.c : "transparent"
                border.color: row.c; border.width: 2
                Icon { anchors.centerIn: parent; name: "check"; on: row.c; size: 18; visible: modelData.done }
                MouseArea { anchors.fill: parent; anchors.margins: -12
                    onClicked: Api.patch("/tasks/" + modelData.id, { done: !modelData.done }, function() { p.load() }) } }
            CText { text: modelData.title; anchors.left: box.right; anchors.leftMargin: Theme.s4
                    anchors.right: due.left; anchors.rightMargin: Theme.s3; anchors.verticalCenter: parent.verticalCenter
                    muted: modelData.done; font.strikeout: modelData.done }
            CText { id: due; text: modelData.due_date ? (row.late ? "Late, " : "") + Qt.formatDate(new Date(modelData.due_date + "T00:00"), "ddd, MMM d") : ""
                    font.pixelSize: Theme.sizeSmall + 1; color: row.late ? Theme.critical : Theme.textSecondary; anchors.right: whoArea.left; anchors.rightMargin: Theme.s3
                    anchors.verticalCenter: parent.verticalCenter }
            Item { id: whoArea; objectName: "assignee"; height: parent.height; width: whoRow.width + Theme.s3
                anchors.right: del.left; anchors.rightMargin: Theme.s2
                Row { id: whoRow; anchors.verticalCenter: parent.verticalCenter; anchors.right: parent.right; spacing: Theme.s2
                    CText { text: row.who ? row.who.name : "Assign"; role: "small"; secondary: true; anchors.verticalCenter: parent.verticalCenter }
                    Face { who: row.who } }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                            onClicked: { p.editing = modelData; p.loadPeople(); sheet.open() } } }
            IconButton { id: del; icon: "trash"; anchors.right: parent.right; anchors.rightMargin: Theme.s2
                         anchors.verticalCenter: parent.verticalCenter
                         onClicked: Api.del("/tasks/" + modelData.id, function() { p.load() }) }
        }
        CText { visible: p.shown.length === 0; anchors.centerIn: parent; secondary: true
                text: p.filter === "me" ? "Nothing is assigned to you." : "No tasks. Add one above." }
    }

    Sheet { id: sheet; objectName: "assignSheet"
        sheetHeight: Math.min(p.height * 0.85, 190 + (p.people.length + 1) * 72)
        Column { anchors.fill: parent; spacing: Theme.s2
            CText { text: "Who is this for?"; role: "heading" }
            CText { text: p.editing ? p.editing.title : ""; secondary: true; width: parent.width; bottomPadding: Theme.s2 }
            Flickable { width: parent.width; height: parent.height - 80; contentHeight: names.height; clip: true; boundsBehavior: Flickable.StopAtBounds
                Column { id: names; width: parent.width; spacing: Theme.s1
                    Repeater { model: [{ id: null, name: "Anyone", role: "" }].concat(p.people)
                        ListRow { width: names.width; title: modelData.name; detail: modelData.role; icon: "user"
                            selected: !!p.editing && p.editing.assigned_to === modelData.id
                            onClicked: { p.assign(p.editing, modelData.id); sheet.close() }
                            Icon { name: "check"; size: 22; visible: !!p.editing && p.editing.assigned_to === modelData.id } } } } } }
    }
}

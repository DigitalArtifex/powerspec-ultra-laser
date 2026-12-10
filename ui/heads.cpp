#include "heads.h"
#include <QDir>
#include <QFileDialog>
#include <QJsonDocument>
#include <QSaveFile>
#include <QSqlError>
#include <QSqlQuery>
#include <cmath>

static QString validate(const QVariantMap &head)
{
    for (const auto key : {"name", "type"}) {
        const auto field = head.value(key);
        if (field.typeId() != QMetaType::QString || field.toString().trimmed().isEmpty()
            || field.toString().size() > 80)
            return "Enter a head name and type (up to 80 characters)";
    }
    for (const auto key : {"watts","wavelength","focal","working","gap","reference","x","y","z"}) {
        const auto field = head.value(key);
        if (!field.isValid() || field.isNull()) {
            if (QString(key) == "watts")
                return "Enter optical power in watts";
            continue;
        }
        const bool signedValue = QStringList{"reference","x","y","z"}.contains(key);
        const double n = field.toDouble();
        if ((field.typeId() != QMetaType::Double && field.typeId() != QMetaType::Int
             && field.typeId() != QMetaType::LongLong) || !std::isfinite(n)
            || std::abs(n) > 100000 || (!signedValue && n <= 0))
            return QString("Invalid value for %1").arg(key);
    }
    return {};
}

Heads::Heads(const QString &path) : db(QSqlDatabase::addDatabase("QSQLITE", "laserHeads"))
{
    QDir().mkpath(QFileInfo(path).absolutePath());
    db.setDatabaseName(path);
    if (!db.open()) {
        fail(db.lastError().text());
        return;
    }
    QSqlQuery q(db);
    if (!q.exec("CREATE TABLE IF NOT EXISTS heads(id INTEGER PRIMARY KEY, rev INTEGER, "
                "active INTEGER, profiles TEXT)") ||
        !q.exec("SELECT rev,active,profiles FROM heads WHERE id=1")) {
        fail(q.lastError().text());
        return;
    }
    if (!q.next()) {
        save(-1, {{"name","Blue Diode 7W"},{"type","Blue diode"},{"watts",7}});
        return;
    }
    const auto list = QJsonDocument::fromJson(q.value(2).toByteArray()).toVariant().toList();
    const int index = q.value(1).toInt();
    if (index < 0 || index >= list.size() ||
        std::any_of(list.begin(), list.end(), [](const QVariant &v) {
            return !validate(v.toMap()).isEmpty();
        })) {
        fail("Invalid saved profiles");
        return;
    }
    items = list;
    current = index;
    revision = q.value(0).toInt();
}

bool Heads::fail(const QString &message)
{
    problem = message;
    emit changed();
    return false;
}

bool Heads::commit(const QVariantList &list, int index)
{
    QSqlQuery q(db);
    // Commit selection and profiles together and reject stale edits from another window.
    q.prepare(revision ? "UPDATE heads SET rev=rev+1, active=?, profiles=? WHERE id=1 AND rev=?"
                       : "INSERT INTO heads(id,rev,active,profiles) VALUES(1,1,?,?)");
    q.addBindValue(index);
    q.addBindValue(QJsonDocument::fromVariant(list).toJson(QJsonDocument::Compact));
    if (revision)
        q.addBindValue(revision);
    if (!q.exec())
        return fail(q.lastError().text());
    if (q.numRowsAffected() != 1)
        return fail("Profiles changed elsewhere. Reopen the app.");
    ++revision;
    items = list;
    current = index;
    problem.clear();
    emit changed();
    return true;
}

bool Heads::save(int index, QVariantMap head)
{
    if (index < -1 || index >= items.size())
        return fail("Unknown head");
    const auto issue = validate(head);
    if (!issue.isEmpty())
        return fail(issue);
    const QString name = head["name"].toString().trimmed();
    head["name"] = name;
    for (int i = 0; i < items.size(); ++i)
        if (i != index && !name.compare(items[i].toMap()["name"].toString(), Qt::CaseInsensitive))
            return fail("Head name already in use");
    auto list = items;
    if (index == -1) {
        index = list.size();
        list.append(head);
    } else {
        list[index] = head;
    }
    return commit(list, index);
}

bool Heads::select(int index)
{
    return index >= 0 && index < items.size() && commit(items, index);
}

bool Heads::remove(int index)
{
    if (items.size() <= 1 || index < 0 || index >= items.size())
        return fail("Keep at least one profile");
    auto list = items;
    list.removeAt(index);
    return commit(list, current > index ? current-1 : std::min(current, int(list.size()-1)));
}

void Heads::importFile()
{
    const auto path = QFileDialog::getOpenFileName(nullptr, "Import head", {}, "Head (*.json)");
    if (path.isEmpty()) return;
    QFile file(path);
    if (!file.open(QIODevice::ReadOnly) || file.size() > 65536) {
        fail("Cannot read profile (64 KiB maximum)");
        return;
    }
    save(-1, QJsonDocument::fromJson(file.readAll()).toVariant().toMap());
}

void Heads::exportFile()
{
    if (current < 0) return;
    const auto path = QFileDialog::getSaveFileName(nullptr, "Export head", "head.json", "Head (*.json)");
    if (path.isEmpty()) return;
    QSaveFile file(path);
    const auto data = QJsonDocument::fromVariant(items[current]).toJson();
    if (!file.open(QIODevice::WriteOnly) || file.write(data) != data.size() || !file.commit())
        fail(file.errorString());
    else {
        problem.clear();
        emit changed();
    }
}

QVariantMap Heads::calculate(double height, double offset) const
{
    if (current < 0 || !std::isfinite(height) || !std::isfinite(offset) || height < 0)
        return {{"error","Check object height and focus offset"}};
    const auto head = items[current].toMap();
    for (const auto key : {"working", "gap", "reference"})
        if (!head.contains(key) || head.value(key).isNull())
            return {{"error","Set working distance, bed gap and reference Z"}};
    const double distance = head.value("working").toDouble() + offset;
    const double z = head.value("reference").toDouble() + height + distance
                     - head.value("gap").toDouble() + head.value("z").toDouble();
    if (distance <= 0 || !std::isfinite(z))
        return {{"error","Invalid focus distance"}};
    return {{"target",z},{"distance",distance}};
}

#include "heads.h"
#include <QCoreApplication>
#include <QTemporaryDir>
#include <cmath>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    QTemporaryDir dir;
    const auto path = dir.filePath("heads.sqlite");
    if (!dir.isValid())
        qFatal("Cannot create temporary folder");
    {
        Heads db(path);
        if (db.active() != 0 || db.profiles().first().toMap()["watts"].toDouble() != 7 ||
            !db.calculate(0, 0).contains("error") || db.remove(0))
            qFatal("Invalid default head or missing calibration accepted");
        QVariantMap profile{{"name", "Test"}, {"type", "Custom"}, {"watts", 4.5},
                            {"working", 20}, {"reference", -60}, {"gap", 40},
                            {"z", -0.3}, {"focal", 28}};
        if (!db.save(-1, profile) || db.save(-1, profile) || db.active() != 1)
            qFatal("Profile creation or uniqueness failed");
        profile["watts"] = -1;
        if (db.save(1, profile) || !db.calculate(-2, 0).contains("error")
            || !db.calculate(0, -20).contains("error"))
            qFatal("Invalid input accepted");
    }
    QSqlDatabase::removeDatabase("laserHeads");
    Heads reopened(path);
    auto target = reopened.calculate(10, 0.5);
    if (reopened.active() != 1 || std::abs(target["target"].toDouble() + 69.8) > 1e-6
        || target["distance"].toDouble() != 20.5)
        qFatal("Saved head or signed focus adjustment failed");
    if (!reopened.select(0) || !reopened.calculate(10, 0).contains("error")
        || !reopened.remove(1) || reopened.profiles().size() != 1)
        qFatal("Calibration leaked across heads or deletion failed");
}

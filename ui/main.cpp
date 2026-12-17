#include "heads.h"
#include "link.h"
#include <QCommandLineParser>
#include <QStandardPaths>
#include "preview.h"
#include <QApplication>
#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QLocalSocket>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTimer>

class Machine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QVariantMap status READ status NOTIFY changed)
    Q_PROPERTY(QVariantMap profile MEMBER profile NOTIFY changed)
    Q_PROPERTY(bool busy READ busy NOTIFY changed)
public:
    QVariantMap status() const { return report; }
    bool busy() const { return waiting; }

    explicit Machine(Link &link) : endpoint(link)
    {
        connect(&link, &Link::switched, this, [this] {
            ++session;
            ++generation;
            profile.clear();
            report.clear();
            waiting = polling = false;
            emit changed();
            refresh();
        });
        connect(&poll, &QTimer::timeout, this, &Machine::refresh);
        poll.start(250);
        refresh();
    }

    Q_INVOKABLE void send(const QStringList &args)
    {
        if (args.isEmpty() || !report.value("connected").toBool())
            return;
        const auto action = args.first();
        const bool motion = action == "jog" || action == "home";
        if (motion) {
            const QString state = report.value("state").toString();
            if (waiting || report.value("pending").toBool() ||
                (state != "Idle" && !(action == "home" && state == "Alarm")))
                return;
            waiting = true;
            emit changed();
        }
        request(args, motion);
    }

signals:
    void changed();
    void message(QString text);

private:
    Link &endpoint;
    int session = 0;
    QTimer poll;
    QVariantMap report, profile;
    bool polling = false;
    bool waiting = false;
    int generation = 0;

    void refresh()
    {
        if (!polling) {
            polling = true;
            request({"status"}, false);
        }
    }

    void request(const QStringList &args, bool motion)
    {
        // A separate socket keeps cancel and reset available during homing.
        auto socket = new QLocalSocket(this);
        const auto action = args.first();
        const int sequence = generation;
        auto finish = [this, socket, action, motion, sequence, epoch=session](QJsonObject result) {
            if (socket->property("finished").toBool())
                return;
            socket->setProperty("finished", true);
            socket->deleteLater();
            if (epoch != session) return;
            const bool ok = result.value("ok").toBool();
            const QString failure = result.value("error").toString("Invalid service response");
            if (action == "status") {
                polling = false;
                if (sequence == generation) {
                    report = ok ? result.toVariantMap() : QVariantMap{{"problem", failure}};
                    if (ok) profile = report.value("machine").toMap();
                }
            } else {
                if (motion)
                    waiting = false;
                ++generation;
                report.clear();
                emit message(ok ? QString() : failure);
                refresh();
            }
            emit changed();
        };
        connect(socket, &QLocalSocket::connected, socket, [this, socket, args, epoch=session] {
            if (epoch != session || socket->property("finished").toBool()) return;
            socket->write(QJsonDocument(QJsonArray::fromStringList(args))
                          .toJson(QJsonDocument::Compact) + '\n');
        });
        connect(socket, &QLocalSocket::readyRead, socket, [socket, finish] {
            if (socket->canReadLine())
                finish(QJsonDocument::fromJson(socket->readLine()).object());
        });
        connect(socket, &QLocalSocket::errorOccurred, socket, [socket, finish](QLocalSocket::LocalSocketError) {
            finish({{"error", socket->errorString()}});
        });
        QTimer::singleShot(action == "home" ? 605000 : (motion || action == "settings") ? 5500 : 1200,
                           socket, [finish] { finish({{"error", "Service timed out"}}); });
        socket->connectToServer(endpoint.path());
    }
};

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    app.setApplicationName("PowerSpec Laser");
    QCommandLineParser parser;
    parser.addHelpOption();
    parser.addOption({"local","Lock this session to the local controller"});
    parser.addOption({"kiosk","Run without desktop window decorations"});
    parser.addOption({"ssh","Remote Pi user@host","target"});
    parser.addOption({"port","SSH port","port","22"});
    parser.addPositionalArgument("job","Optional G-code file","[job]");
    parser.process(app);
    const bool kiosk = parser.isSet("kiosk");
    Link link(parser.isSet("local") || kiosk, !parser.isSet("ssh") && !kiosk);
    if (parser.isSet("ssh") && (parser.value("ssh").isEmpty() ||
        !link.select(parser.value("ssh"),parser.value("port").toInt()))) {
        qWarning("Invalid SSH destination or incompatible --local");
        return 2;
    }
    Machine machine(link);
    qmlRegisterType<Preview>("PowerSpec", 1, 0, "ToolpathView");
    Heads heads(QStandardPaths::writableLocation(QStandardPaths::AppDataLocation) + "/heads.sqlite");
    QQmlApplicationEngine engine;
    engine.rootContext()->setContextProperty("endpoint", &link);
    engine.rootContext()->setContextProperty("kioskMode", kiosk);
    engine.rootContext()->setContextProperty("heads", &heads);
    engine.rootContext()->setContextProperty("machine", &machine);
    engine.rootContext()->setContextProperty("initialFile", parser.positionalArguments().value(0));
    engine.load(QUrl("qrc:/Main.qml"));
    if (engine.rootObjects().isEmpty())
        return 1;
    return app.exec();
}

#include "main.moc"

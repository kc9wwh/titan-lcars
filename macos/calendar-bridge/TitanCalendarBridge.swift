import Foundation
import AppKit
import EventKit
import Darwin

// Titan Calendar Bridge: reads macOS Calendar.app via EventKit and serves
// normalized events over a Unix socket / Firefox native messaging.
//
// Modes:
//   --authorize    One-time TCC prompt (run via `open -a`, so the prompt is
//                  attributed to this bundle, not Firefox).
//   --socket       launchd socket-activated server; exits after ~3 s idle.
//   --native-host  Firefox native messaging host: reads one 4-byte LE framed
//                  JSON request, forwards it over the socket, frames the reply.

let socketPath = ProcessInfo.processInfo.environment["TITAN_CAL_SOCKET"]
    ?? (NSHomeDirectory() as NSString).appendingPathComponent("Library/Caches/titan-cal.sock")

func writeJSON(_ object: Any, to fd: Int32) {
    guard let data = try? JSONSerialization.data(withJSONObject: object) else { return }
    var line = data
    line.append(10)
    _ = line.withUnsafeBytes { Darwin.write(fd, $0.baseAddress, line.count) }
}

func readLine(from fd: Int32) -> Data? {
    var data = Data()
    var byte: UInt8 = 0
    while true {
        let n = Darwin.read(fd, &byte, 1)
        if n <= 0 { return data.isEmpty ? nil : data }
        if byte == 10 { break }
        data.append(byte)
    }
    return data
}

func readExactly(_ fd: Int32, _ count: Int) -> Data? {
    var data = Data()
    while data.count < count {
        var chunk = [UInt8](repeating: 0, count: count - data.count)
        let n = Darwin.read(fd, &chunk, chunk.count)
        if n <= 0 { return data.isEmpty ? nil : data }
        data.append(contentsOf: chunk.prefix(n))
    }
    return data
}

func hexColor(_ color: NSColor) -> String {
    guard let rgb = color.usingColorSpace(.deviceRGB) else { return "#70778F" }
    return String(format: "#%02X%02X%02X",
                  Int(rgb.redComponent * 255), Int(rgb.greenComponent * 255),
                  Int(rgb.blueComponent * 255))
}

func safeURL(from raw: String?) -> String? {
    guard let raw, let url = URL(string: raw), url.scheme == "http" || url.scheme == "https"
    else { return nil }
    return url.absoluteString
}

func meetingURL(_ event: EKEvent) -> String? {
    if let url = safeURL(from: event.url?.absoluteString) { return url }
    for source in [event.location, event.notes] {
        guard let source,
              let match = source.range(of: #"https?://[^\s]+(?:[^\s,);]+)?"#,
                                       options: .regularExpression)
        else { continue }
        if let url = safeURL(from: String(source[match])) { return url }
    }
    return nil
}

func handleRequest(_ data: Data, store: EKEventStore) -> Any {
    guard let request = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
    else { return ["ok": false, "code": "bridge_unavailable", "error": "Bad request."] }
    let authStatus = EKEventStore.authorizationStatus(for: .event)
    let authorized: Bool
    if #available(macOS 14.0, *) {
        authorized = authStatus == .fullAccess
    } else {
        authorized = authStatus == .authorized
    }
    guard authorized
    else { return ["ok": false, "code": "permission_denied", "error": "Calendar access not granted."] }

    if (request["cmd"] as? String) == "status" {
        return ["ok": true, "code": "ok"]
    }
    guard let startMs = request["startMs"] as? Double,
          let endMs = request["endMs"] as? Double
    else { return ["ok": false, "code": "bridge_unavailable", "error": "Missing window."] }

    let allCalendars = store.calendars(for: .event).sorted { $0.title < $1.title }
    let calendarList = allCalendars.map { cal in
        ["id": cal.calendarIdentifier, "title": cal.title,
         "source": cal.source.title, "color": hexColor(cal.color)]
    }
    // calendarIds absent/null means every calendar; an explicit empty array
    // means the user hid all calendars and should get no events.
    let selected: Set<String>? = (request["calendarIds"] as? [String]).map(Set.init)
    let calendars = selected.map { ids in allCalendars.filter { ids.contains($0.calendarIdentifier) } } ?? allCalendars
    if calendars.isEmpty {
        return ["ok": true, "calendars": calendarList, "events": []]
    }
    let start = Date(timeIntervalSince1970: startMs / 1000)
    let end = Date(timeIntervalSince1970: endMs / 1000)
    let predicate = store.predicateForEvents(withStart: start, end: end, calendars: calendars)
    let events = store.events(matching: predicate).sorted { $0.startDate < $1.startDate }

    var out: [[String: Any]] = []
    for event in events {
        guard let startDate = event.startDate, let endDate0 = event.endDate else { continue }
        if event.status == .canceled { continue }
        if let attendee = event.attendees?.first(where: { $0.isCurrentUser }),
           attendee.participantStatus == .declined { continue }
        var endDate = endDate0
        if event.isAllDay {
            // EventKit returns 23:59:59 inclusive; make it next-day midnight exclusive.
            let cal = Calendar.current
            if let next = cal.date(byAdding: .day, value: 1, to: cal.startOfDay(for: endDate)) {
                endDate = next
            }
        }
        out.append([
            "uid": event.eventIdentifier ?? "",
            "title": event.title ?? "(No title)",
            "startMs": startDate.timeIntervalSince1970 * 1000,
            "endMs": endDate.timeIntervalSince1970 * 1000,
            "allDay": event.isAllDay,
            "location": event.location ?? "",
            "url": meetingURL(event) as Any,
            "calName": event.calendar.title,
            "calendarId": event.calendar.calendarIdentifier
        ])
        if out.count >= 150 { break }
    }
    return [
        "ok": true,
        "calendars": calendarList,
        "events": out
    ]
}

func authorize() -> Int32 {
    let store = EKEventStore()
    let sem = DispatchSemaphore(value: 0)
    var granted = false
    if #available(macOS 14.0, *) {
        store.requestFullAccessToEvents { ok, _ in granted = ok; sem.signal() }
    } else {
        store.requestAccess(to: .event) { ok, _ in granted = ok; sem.signal() }
    }
    _ = sem.wait(timeout: .now() + 60)
    return granted ? 0 : 2
}

func runSocket() {
    // launch_activate_socket is imported as taking a pointer to a non-optional
    // fd pointer and overwrites it with a malloc'd array; a nil IUO for &fds
    // would trap before the call.
    var fds = UnsafeMutablePointer<Int32>(bitPattern: 1)!
    var cnt: Int = 0
    guard launch_activate_socket("Listeners", &fds, &cnt) == 0, cnt > 0 else {
        fputs("launch_activate_socket failed\n", stderr); exit(1)
    }
    defer { free(UnsafeMutableRawPointer(fds)) }
    let fd = fds.pointee
    guard fd >= 0 else { exit(1) }
    var timeout = pollfd(fd: fd, events: Int16(POLLIN), revents: 0)
    while true {
        // Idle ~3 s so the process exits and uses 0 MB RAM when idle.
        timeout.revents = 0
        let ready = poll(&timeout, 1, 3000)
        if ready <= 0 { break }
        var addr = sockaddr()
        var addrLen = socklen_t(MemoryLayout<sockaddr>.size)
        let client = accept(fd, &addr, &addrLen)
        guard client >= 0 else { break }
        if let line = readLine(from: client) {
            let store = EKEventStore()
            writeJSON(handleRequest(line, store: store), to: client)
        }
        close(client)
    }
    close(fd)
}

func runNativeHost() {
    func reply(_ object: Any) {
        guard let data = try? JSONSerialization.data(withJSONObject: object) else { return }
        var frame = UInt32(data.count).littleEndian
        _ = withUnsafeBytes(of: &frame) { Darwin.write(STDOUT_FILENO, $0.baseAddress, 4) }
        _ = data.withUnsafeBytes { Darwin.write(STDOUT_FILENO, $0.baseAddress, data.count) }
    }
    guard let lenData = readExactly(STDIN_FILENO, 4), lenData.count == 4 else {
        reply(["ok": false, "code": "bridge_unavailable", "error": "Bad native frame."]); return
    }
    let length = lenData.withUnsafeBytes { $0.load(as: UInt32.self).littleEndian }
    guard length > 0, length <= 1_048_576,
          let request = readExactly(STDIN_FILENO, Int(length)), request.count == Int(length)
    else { reply(["ok": false, "code": "bridge_unavailable", "error": "Bad native frame."]); return }

    var addr = sockaddr_un()
    addr.sun_family = sa_family_t(AF_UNIX)
    let pathBytes = Array(socketPath.utf8)
    withUnsafeMutableBytes(of: &addr.sun_path) { raw in
        Darwin.memcpy(raw.baseAddress, pathBytes, pathBytes.count)
        raw[pathBytes.count] = 0
    }
    let fd = socket(AF_UNIX, SOCK_STREAM, 0)
    let connected = withUnsafePointer(to: &addr) {
        Darwin.connect(fd, UnsafeRawPointer($0).assumingMemoryBound(to: sockaddr.self),
                       socklen_t(MemoryLayout<sockaddr_un>.size))
    }
    if fd < 0 || connected != 0 {
        close(fd)
        reply(["ok": false, "code": "bridge_unavailable", "error": "Calendar bridge socket unavailable."])
        return
    }
    var line = request
    line.append(10)
    _ = line.withUnsafeBytes { Darwin.write(fd, $0.baseAddress, line.count) }
    if let response = readLine(from: fd) {
        if let object = try? JSONSerialization.jsonObject(with: response) { reply(object); close(fd); return }
    }
    close(fd)
    reply(["ok": false, "code": "bridge_unavailable", "error": "Calendar bridge returned nothing."])
}

let args = CommandLine.arguments
switch args.dropFirst().first {
case "--authorize": exit(authorize())
case "--socket": runSocket()
case "--native-host": runNativeHost()
default: fputs("Usage: TitanCalendarBridge --authorize|--socket|--native-host\n", stderr); exit(1)
}

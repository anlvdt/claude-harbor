import AppKit
import Foundation
import Darwin

// Deliberately closed vocabulary: never persist backend output, paths, names,
// session IDs, transcripts, or localized error descriptions in the activity log.
struct OperationSummary: Codable {
    enum Kind: String, Codable {
        case sync, transfer, historyImport, verify, repair, recovery, create, selection, open, health
        var title: String {
            switch self {
            case .sync: return L("Đồng bộ", "Sync")
            case .transfer: return L("Chuyển phiên", "Transfer sessions")
            case .historyImport: return L("Nhập lịch sử", "Import History")
            case .verify: return L("Xác minh lịch sử", "Verify History")
            case .repair: return L("Sửa app", "Repair App")
            case .recovery: return L("Phục hồi", "Recover")
            case .create: return L("Thêm tài khoản", "Add Account")
            case .selection: return L("Lưu lựa chọn", "Save Selection")
            case .open: return L("Mở app", "Open App")
            case .health: return L("Kiểm tra app", "Check App")
            }
        }
    }
    enum Outcome: String, Codable {
        case succeeded, failed, cancelled, needsAttention
        var title: String {
            switch self {
            case .succeeded: return L("Hoàn tất", "Completed")
            case .failed: return L("Thất bại", "Failed")
            case .cancelled: return L("Đã hủy", "Cancelled")
            case .needsAttention: return L("Cần kiểm tra", "Needs attention")
            }
        }
    }
    let date: Date
    let kind: Kind
    let outcome: Outcome
    let profiles: Int?
    let sessions: Int?
    let filesChanged: Int?

    init(kind: Kind, outcome: Outcome, report: Report? = nil, date: Date = Date()) {
        self.date = date; self.kind = kind; self.outcome = outcome
        profiles = report.map { max(0, $0.profiles) }
        sessions = report.map { max(0, $0.sessions) }
        filesChanged = report.map { max(0, $0.filesChanged) }
    }
}

struct OperationActivityStore {
    static let limit = 100
    static let byteLimit = 128 * 1024
    let directory: URL
    var file: URL { directory.appendingPathComponent("ui-activity.json") }

    // Refuse symlinked logs and bound reads even if another process replaces a file.
    static func readBounded(_ url: URL, limit: Int) throws -> Data {
        let descriptor = Darwin.open(url.path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK)
        guard descriptor >= 0 else { throw CocoaError(.fileReadNoPermission) }
        let handle = FileHandle(fileDescriptor: descriptor, closeOnDealloc: true)
        defer { try? handle.close() }
        var info = stat()
        guard fstat(descriptor, &info) == 0, info.st_mode & S_IFMT == S_IFREG,
              info.st_size <= limit else { throw CocoaError(.fileReadTooLarge) }
        let data = try handle.read(upToCount: limit + 1) ?? Data()
        guard data.count <= limit else { throw CocoaError(.fileReadTooLarge) }
        return data
    }
    func load() throws -> [OperationSummary] {
        guard FileManager.default.fileExists(atPath: file.path) else { return [] }
        return Array(try JSONDecoder().decode([OperationSummary].self,
                    from: Self.readBounded(file, limit: Self.byteLimit)).suffix(Self.limit))
    }
    func append(_ entry: OperationSummary) throws {
        var entries = try load()
        entries.append(entry); entries = Array(entries.suffix(Self.limit))
        let data = try JSONEncoder().encode(entries)
        guard data.count <= Self.byteLimit else { throw CocoaError(.fileWriteOutOfSpace) }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                               attributes: [.posixPermissions: 0o700])
        guard try directory.resourceValues(forKeys: [.isSymbolicLinkKey]).isSymbolicLink != true else {
            throw CocoaError(.fileWriteNoPermission)
        }
        let temporary = directory.appendingPathComponent(".ui-activity-" + UUID().uuidString)
        let descriptor = Darwin.open(temporary.path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0o600)
        guard descriptor >= 0 else { throw CocoaError(.fileWriteNoPermission) }
        let handle = FileHandle(fileDescriptor: descriptor, closeOnDealloc: true)
        defer { try? handle.close(); try? FileManager.default.removeItem(at: temporary) }
        try handle.write(contentsOf: data)
        try handle.close()
        guard rename(temporary.path, file.path) == 0 else { throw CocoaError(.fileWriteUnknown) }
    }
}

struct VerificationSummary: Decodable {
    let profiles: Int
    let sessionGroups: Int
    let incompleteGroups: Int
    let missingTranscripts: [String]
    let conversationMismatches: [String]
    let auxiliaryMismatches: [String]
    let duplicateMembers: [String]
    struct RecordError: Decodable {
        let record: String?
        let profile: String?
        let reason: String?
        let detail: String?
    }
    let recordErrors: [RecordError]
    var issueCount: Int {
        incompleteGroups + missingTranscripts.count + conversationMismatches.count + auxiliaryMismatches.count + duplicateMembers.count + recordErrors.count
    }
    var text: String {
        L("\(profiles) tài khoản · \(sessionGroups) nhóm phiên · \(issueCount) vấn đề\nThiếu nhóm: \(incompleteGroups); thiếu bản ghi: \(missingTranscripts.count); hội thoại khác: \(conversationMismatches.count); tệp phụ khác: \(auxiliaryMismatches.count); trùng thành viên: \(duplicateMembers.count); lỗi bản ghi: \(recordErrors.count).", "\(profiles) accounts · \(sessionGroups) session groups · \(issueCount) issues\nMissing groups: \(incompleteGroups); missing transcripts: \(missingTranscripts.count); conversation mismatches: \(conversationMismatches.count); auxiliary file mismatches: \(auxiliaryMismatches.count); duplicate members: \(duplicateMembers.count); record errors: \(recordErrors.count).")
    }
}

enum HistoryImportSource {
    static func validate(_ url: URL) throws -> URL {
        guard url.isFileURL else { throw CocoaError(.fileReadUnsupportedScheme) }
        let source = url.standardizedFileURL.resolvingSymlinksInPath()
        var isDirectory: ObjCBool = false
        let projects = source.appendingPathComponent("projects")
        guard FileManager.default.fileExists(atPath: projects.path, isDirectory: &isDirectory),
              isDirectory.boolValue, FileManager.default.isReadableFile(atPath: projects.path) else {
            throw NSError(domain: "HistoryImport", code: 1, userInfo: [NSLocalizedDescriptionKey:
                L("Chọn thư mục cấu hình Claude Code có thư mục projects đọc được (thường là ~/.claude), không chọn một tệp transcript hoặc thư mục projects.", "Choose a Claude Code configuration folder with a readable projects folder (usually ~/.claude), rather than a transcript file or the projects folder itself.")])
        }
        return source
    }
    static func confirmation(source: URL, targets: [Profile], desktopRoot: URL? = nil) -> String {
        L("Nguồn: \(source.path)\nMetadata Desktop: \(desktopRoot?.path ?? L("Không dùng (mặc định)", "Not used (default)"))\n\nNhập vào \(targets.count) tài khoản đã chọn:\n", "Source: \(source.path)\nDesktop metadata: \(desktopRoot?.path ?? L("Không dùng (mặc định)", "Not used (default)"))\n\nImport into \(targets.count) selected accounts:\n") + targets.map(\.name).joined(separator: "\n") +
        L("\n\nLịch sử Code local từ nguồn này sẽ được sao chép và hợp nhất vào các tài khoản trên. Harbor giữ nhánh khác nhau và tạo bản sao lưu trước khi ghi. Nguồn không bị chỉnh sửa. Không nhập đăng nhập, Chat web, Cowork hoặc dữ liệu cloud.\n\nĐóng Claude và công cụ đang ghi nguồn trước khi tiếp tục. Không dùng nguồn thuộc tài khoản Harbor; hãy dùng Đồng bộ cho các tài khoản đó.", "\n\nLocal Code history from this source will be copied and merged into the accounts above. Harbor preserves different branches and creates a backup before writing. The source is not modified. Sign-ins, web Chat, Cowork, and cloud data are not imported.\n\nClose Claude and any tools writing to the source before continuing. Do not use a source belonging to a Harbor account; use Sync for those accounts.")
    }
}

@MainActor extension Manager {
    var historyTargets: [Profile] { profiles.filter { $0.syncEnabled && $0.ready } }
    var historyActionAvailable: Bool {
        !working && runtimeReady && !recoveryNeeded && window?.attachedSheet == nil &&
        !historyTargets.isEmpty && !profiles.contains(where: \.running) &&
        !historyTargets.contains { $0.health.contains(where: \.blocking) }
    }
    func recordActivity(_ kind: OperationSummary.Kind, _ outcome: OperationSummary.Outcome, report: Report? = nil) {
        guard let activityStore else { return }
        do { try activityStore.append(OperationSummary(kind: kind, outcome: outcome, report: report)); activityWarning = nil }
        catch { activityWarning = L("Không lưu được nhật ký hoạt động. Báo cáo runtime và bản sao lưu vẫn nằm trong thư mục Harbor.", "Could not save the activity log. Runtime reports and backups remain in the Harbor folder.") }
    }
    // AppKit may clear attachedSheet after its completion handler returns.
    // Advance to the next main-queue turn before presenting or guarding again.
    func afterHistorySheetDismissal() async {
        await withCheckedContinuation { continuation in
            DispatchQueue.main.async { continuation.resume() }
        }
    }
    func historyFolderPanel(desktop: Bool = false) -> NSOpenPanel {
        let panel = NSOpenPanel()
        panel.title = desktop ? L("Chọn metadata Claude Desktop", "Choose Claude Desktop Metadata") : L("Chọn nguồn lịch sử Claude Code", "Choose a Claude Code History Source")
        panel.message = desktop ? L("Chọn thư mục dữ liệu Desktop tương ứng với nguồn Code, để giữ liên kết chuỗi phiên cũ.", "Choose the Desktop data folder matching the Code source to preserve links between earlier sessions.") : L("Chọn thư mục cấu hình chứa projects (thường là ~/.claude).", "Choose the configuration folder containing projects (usually ~/.claude).")
        panel.prompt = L("Chọn thư mục", "Choose Folder")
        panel.canChooseFiles = false; panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false; panel.canCreateDirectories = false
        panel.showsHiddenFiles = true; panel.resolvesAliases = true
        return panel
    }
    @objc func importHistory() {
        guard historyActionAvailable else { return }
        setPhase(.configuring)
        Task {
            do {
                let panel = historyFolderPanel()
                let response = await panel.beginSheetModal(for: window)
                await afterHistorySheetDismissal()
                guard response == .OK, let url = panel.url else { cancelHistoryImport(); return }
                let source = try HistoryImportSource.validate(url)
                let metadata = NSAlert(); metadata.messageText = L("Dùng metadata Claude Desktop?", "Use Claude Desktop metadata?")
                metadata.informativeText = L("Không dùng là mặc định. Nếu có thư mục dữ liệu Desktop tương ứng với nguồn Code, bạn có thể chọn để giữ liên kết các phiên trước trong cùng chuỗi. Thư mục metadata chỉ được đọc.", "Metadata is unused by default. If you have a Desktop data folder matching the Code source, you can select it to preserve links to earlier sessions in the same chain. The metadata folder is read-only.")
                metadata.addButton(withTitle: L("Không dùng metadata", "Skip Metadata"))
                metadata.addButton(withTitle: L("Chọn thư mục Desktop…", "Choose Desktop Folder…"))
                metadata.addButton(withTitle: L("Hủy nhập", "Cancel Import"))
                let metadataChoice = await metadata.beginSheetModal(for: window)
                await afterHistorySheetDismissal()
                if metadataChoice == .alertThirdButtonReturn { cancelHistoryImport(); return }
                var desktopRoot: URL?
                if metadataChoice == .alertSecondButtonReturn {
                    let desktop = historyFolderPanel(desktop: true)
                    let choice = await desktop.beginSheetModal(for: window)
                    await afterHistorySheetDismissal()
                    guard choice == .OK, let folder = desktop.url else { cancelHistoryImport(); return }
                    let selected = folder.standardizedFileURL.resolvingSymlinksInPath()
                    let values = try selected.resourceValues(forKeys: [.isDirectoryKey, .isReadableKey])
                    guard values.isDirectory == true, values.isReadable == true else { throw CocoaError(.fileReadNoPermission) }
                    desktopRoot = selected
                }
                let targets = historyTargets
                let alert = NSAlert(); alert.messageText = L("Nhập và chia sẻ lịch sử Code?", "Import and share Code history?")
                alert.informativeText = HistoryImportSource.confirmation(source: source, targets: targets, desktopRoot: desktopRoot)
                alert.addButton(withTitle: L("Hủy", "Cancel")); alert.addButton(withTitle: L("Nhập lịch sử", "Import History"))
                let choice = await alert.beginSheetModal(for: window)
                await afterHistorySheetDismissal()
                guard choice == .alertSecondButtonReturn else { cancelHistoryImport(); return }
                setPhase(.idle)
                await performHistoryImport(source: source, targetIDs: targets.map(\.id), desktopRoot: desktopRoot)
            } catch { status.stringValue = error.localizedDescription; setPhase(.idle) }
        }
    }
    func cancelHistoryImport() {
        status.stringValue = L("Đã hủy nhập lịch sử.", "History import cancelled."); setPhase(.idle)
    }
    func performHistoryImport(source: URL, targetIDs: [String], desktopRoot: URL? = nil) async {
        guard historyActionAvailable, !targetIDs.isEmpty,
              Set(targetIDs) == Set(historyTargets.map(\.id)) else { return }
        setPhase(.importing)
        var applied = false
        var imported: Report?
        do {
            let source = try HistoryImportSource.validate(source)
            var arguments = ["import", "--source", source.path, "--to", targetIDs.joined(separator: ",")]
            if let desktopRoot { arguments += ["--desktop-root", desktopRoot.path] }
            let report = try JSONDecoder().decode(Report.self, from: try await request(arguments))
            imported = report; applied = true
            setPhase(.verifying)
            _ = try await request(["verify"])
            let refreshed = await load(showSummary: false)
            status.stringValue = L("Đã nhập \(report.sessions) phiên vào \(report.profiles) tài khoản; \(report.filesChanged) tệp cập nhật. Xem Báo cáo & sao lưu.", "Imported \(report.sessions) sessions into \(report.profiles) accounts; \(report.filesChanged) files updated. See Reports & Backups.")
            if (report.warnings ?? 0) > 0 { status.stringValue += L(" Có \(report.warnings!) cảnh báo; kiểm tra báo cáo trước khi tiếp tục.", " \(report.warnings!) warnings; check the report before continuing.") }
            if !refreshed { status.stringValue += L("\nChưa làm mới được; bấm Làm mới trước thao tác tiếp theo.", "\nCould not refresh; click Refresh before the next operation.") }
            recordActivity(.historyImport, (report.warnings ?? 0) > 0 || !refreshed ? .needsAttention : .succeeded, report: report)
        } catch {
            let message = error.localizedDescription
            let refreshed = await load(showSummary: false)
            status.stringValue = (applied ? L("Đã ghi nhập nhưng chưa xác minh thành công: ", "Import was written but verification did not succeed: ") : L("Chưa hoàn tất nhập lịch sử: ", "History import did not finish: ")) + message
            if !refreshed { status.stringValue += L("\nChưa làm mới được; bấm Làm mới.", "\nCould not refresh; click Refresh.") }
            else if recoveryNeeded { status.stringValue += L("\nCần phục hồi: đóng các profile rồi chọn Kiểm tra → Phục hồi.", "\nRecovery required: close the profiles, then choose Check → Recover.") }
            recordActivity(.historyImport, applied ? .needsAttention : .failed, report: imported)
        }
        setPhase(.idle)
    }
    @objc func verifyHistory() {
        guard historyActionAvailable else { return }
        setPhase(.verifying)
        Task { await performHistoryVerification(started: true) }
    }
    func performHistoryVerification(started: Bool = false) async {
        guard started ? phase == .verifying : historyActionAvailable else { return }
        setPhase(.verifying)
        do {
            let result = try JSONDecoder().decode(VerificationSummary.self, from: try await request(["verify"]))
            let refreshed = await load(showSummary: false)
            status.stringValue = L("Đã xác minh lịch sử. ", "History verified. ") + result.text
            if !refreshed { status.stringValue += L("\nChưa làm mới được; bấm Làm mới.", "\nCould not refresh; click Refresh.") }
            recordActivity(.verify, result.issueCount == 0 ? .succeeded : .needsAttention)
        } catch {
            let message = error.localizedDescription
            let refreshed = await load(showSummary: false)
            status.stringValue = L("Chưa xác minh thành công: ", "Verification did not succeed: ") + message
            if !refreshed { status.stringValue += L("\nChưa làm mới được; bấm Làm mới.", "\nCould not refresh; click Refresh.") }
            else if recoveryNeeded { status.stringValue += L("\nCần phục hồi trước thao tác tiếp theo.", "\nRecovery is required before the next operation.") }
            recordActivity(.verify, .failed)
        }
        setPhase(.idle)
    }
    func historyReportText() -> String {
        var sections = [L("Báo cáo chỉ đọc · Lịch sử Code local", "Read-only Report · Local Code History")]
        if let report = latestSummary?.lastSync {
            sections.append(L("Lần đồng bộ / nhập gần nhất\n\(report.profiles) tài khoản · \(report.sessions) phiên · \(report.filesChanged) tệp cập nhật · \(report.newBranches) nhánh giữ thêm · \(report.warnings ?? 0) cảnh báo.\nBản sao lưu: \(report.backup.isEmpty ? L("chưa có", "none yet") : L("đã lưu trong thư mục Harbor", "saved in the Harbor folder")).", "Latest sync / import\n\(report.profiles) accounts · \(report.sessions) sessions · \(report.filesChanged) files updated · \(report.newBranches) additional branches preserved · \(report.warnings ?? 0) warnings.\nBackup: \(report.backup.isEmpty ? L("chưa có", "none yet") : L("đã lưu trong thư mục Harbor", "saved in the Harbor folder"))."))
        } else { sections.append(L("Chưa có báo cáo đồng bộ / nhập.", "No sync / import report yet.")) }
        if let activityStore {
            let verificationFile = activityStore.directory.appendingPathComponent("last-verification.json")
            if FileManager.default.fileExists(atPath: verificationFile.path) {
                do {
                    let report = try JSONDecoder().decode(VerificationSummary.self, from: OperationActivityStore.readBounded(verificationFile, limit: 1024 * 1024))
                    sections.append(L("Xác minh đã lưu (phản ánh thời điểm chạy, có thể cũ)\n", "Saved verification (reflects the time it ran and may be outdated)\n") + report.text)
                } catch { sections.append(L("Không đọc được báo cáo xác minh đã lưu.", "Could not read the saved verification report.")) }
            } else { sections.append(L("Chưa có báo cáo xác minh đã lưu.", "No saved verification report yet.")) }
            do {
                let entries = try activityStore.load()
                let formatter = DateFormatter(); formatter.dateStyle = .short; formatter.timeStyle = .short
                formatter.locale = Locale(identifier: L10n.language.rawValue)
                sections.append(L("Hoạt động gần đây (tối đa \(OperationActivityStore.limit) mục)\n", "Recent activity (up to \(OperationActivityStore.limit) entries)\n") + (entries.isEmpty ? L("Chưa có hoạt động được lưu.", "No saved activity yet.") : entries.reversed().map { entry in
                    var line = formatter.string(from: entry.date) + " · " + entry.kind.title + " · " + entry.outcome.title
                    if let profiles = entry.profiles, let sessions = entry.sessions, let files = entry.filesChanged {
                        line += L(" · \(profiles) tài khoản, \(sessions) phiên, \(files) tệp", " · \(profiles) accounts, \(sessions) sessions, \(files) files")
                    }
                    return line
                }.joined(separator: "\n")))
            } catch { sections.append(L("Không đọc được nhật ký hoạt động; nhật ký được giữ nguyên để kiểm tra.", "Could not read the activity log; it has been preserved for inspection.")) }
        }
        if let activityWarning { sections.append(activityWarning) }
        sections.append(L("Nhật ký chỉ lưu thời gian, loại thao tác, kết quả và số lượng. Không lưu đường dẫn, tên tài khoản, nội dung hội thoại hoặc lỗi thô. Mở thư mục để xem báo cáo runtime chi tiết và bản sao lưu; các tệp đó có thể chứa thông tin riêng tư.", "The log stores only timestamps, operation types, outcomes, and counts. It does not store paths, account names, conversation content, or raw errors. Open the folder to view detailed runtime reports and backups; those files may contain private information."))
        return sections.joined(separator: "\n\n")
    }
    @objc func showReport() {
        guard !working, window.attachedSheet == nil else { return }
        let alert = NSAlert(); alert.messageText = L("Báo cáo & hoạt động", "Reports & Activity")
        alert.addButton(withTitle: L("Đóng", "Close")); alert.addButton(withTitle: L("Mở thư mục báo cáo & sao lưu", "Open Reports & Backups Folder"))
        let scroll = NSScrollView(frame: NSRect(x: 0, y: 0, width: 600, height: 360))
        scroll.hasVerticalScroller = true; scroll.borderType = .bezelBorder
        let text = NSTextView(frame: scroll.bounds)
        text.isEditable = false; text.isSelectable = true; text.font = .systemFont(ofSize: 13)
        text.textContainerInset = NSSize(width: 12, height: 12)
        text.isHorizontallyResizable = false; text.isVerticallyResizable = true
        text.autoresizingMask = [.width]; text.textContainer?.widthTracksTextView = true
        text.string = historyReportText(); scroll.documentView = text; alert.accessoryView = scroll
        alert.beginSheetModal(for: window) { [weak self] response in
            guard let self else { return }
            if response == .alertSecondButtonReturn, let directory = self.activityStore?.directory { NSWorkspace.shared.open(directory) }
            DispatchQueue.main.async { [weak self] in self?.updateControls() }
        }
        updateControls()
    }
}

private struct TransferCatalog: Decodable { let choices: [TransferChoice] }

private struct TransferChoice: Decodable {
    let key, title, folder: String
    let project: Bool
    let count: Int
    let date: Double
    var timestamp: String {
        guard date > 0 else { return "" }
        return Date(timeIntervalSince1970: date / 1000).formatted(date: .numeric, time: .shortened) + " · "
    }
    var label: String {
        project ? L("Cả dự án · \(count) phiên", "Entire project · \(count) sessions") : title
    }
}

private struct TransferReport: Decodable {
    let copied, skipped, conflicts, files: Int
}

@MainActor private final class TransferPicker: NSObject, NSSearchFieldDelegate {
    let view = NSView(frame: NSRect(x: 0, y: 0, width: 540, height: 336))
    let search = NSSearchField(frame: NSRect(x: 0, y: 308, width: 540, height: 26))
    var options: [TransferChoice] = []
    var filtered: [TransferChoice] = []
    let next: NSButton
    var choice: TransferChoice?
    var rows: [NSButton] = []
    var paths: [NSTextField] = []
    let prevPage = NSButton()
    let nextPage = NSButton()
    let counter = NSTextField(labelWithString: "")
    var start = 0
    let pageSize = 6

    let accounts: [Profile]
    let project: Bool
    let sourceMenu = NSPopUpButton()
    let targetMenu = NSPopUpButton()
    let direction = NSTextField(labelWithString: "")
    let request: ([String]) async throws -> Data
    var loading: Task<Void, Never>?
    var source: Profile { accounts[sourceMenu.indexOfSelectedItem] }
    var target: Profile { accounts[targetMenu.indexOfSelectedItem] }
    var pair: [String] { [source.id, target.id] }
    init(accounts: [Profile], initial: String?, project: Bool, next: NSButton, request: @escaping ([String]) async throws -> Data) {
        self.accounts = accounts
        self.project = project
        self.request = request
        self.next = next
        super.init()
        view.setFrameSize(NSSize(width: 540, height: 430))
        for (menu, x, title) in [(sourceMenu, CGFloat(0), L("Từ", "From")), (targetMenu, CGFloat(294), L("Đến", "To"))] {
            let label = NSTextField(labelWithString: title)
            label.font = .systemFont(ofSize: 12, weight: .semibold)
            label.frame = NSRect(x: x+4, y: 408, width: 232, height: 19)
            menu.frame = NSRect(x: x, y: 375, width: 246, height: 30)
            menu.setAccessibilityLabel(title)
            menu.addItems(withTitles: accounts.map(\.name))
            menu.target = self; menu.action = #selector(change(_:))
            view.addSubview(label); view.addSubview(menu)
        }
        sourceMenu.selectItem(at: accounts.firstIndex(where: { $0.id == initial }) ?? 0)
        targetMenu.selectItem(at: accounts.firstIndex(where: { $0.id != source.id && $0.running }) ?? (sourceMenu.indexOfSelectedItem == 0 ? 1 : 0))
        let swap = NSButton(image: NSImage(systemSymbolName: "arrow.left.arrow.right", accessibilityDescription: nil)!, target: self, action: #selector(reverseRoute))
        swap.frame = NSRect(x: 250, y: 375, width: 40, height: 30)
        swap.bezelStyle = .rounded
        swap.toolTip = L("Đảo chiều", "Swap accounts")
        swap.setAccessibilityLabel(swap.toolTip)
        view.addSubview(swap)
        direction.frame = NSRect(x: 4, y: 345, width: 532, height: 22)
        direction.font = .systemFont(ofSize: 13, weight: .medium)
        direction.lineBreakMode = .byTruncatingMiddle
        view.addSubview(direction)
        search.placeholderString = L("Tìm dự án, đường dẫn hoặc tên phiên", "Search by folder, path or session title")
        search.delegate = self
        view.addSubview(search)
        for index in 0..<pageSize {
            let y = CGFloat(262 - 45 * index)
            let row = NSButton(radioButtonWithTitle: "", target: self, action: #selector(selectRow(_:)))
            row.frame = NSRect(x: 0, y: y+17, width: 540, height: 22)
            row.tag = index
            row.cell?.lineBreakMode = .byTruncatingTail
            let path = NSTextField(labelWithString: "")
            path.frame = NSRect(x: 19, y: y, width: 516, height: 17)
            path.font = .systemFont(ofSize: 11)
            path.textColor = .secondaryLabelColor
            path.lineBreakMode = .byTruncatingMiddle
            rows.append(row)
            paths.append(path)
            view.addSubview(row)
            view.addSubview(path)
        }
        for button in [prevPage, nextPage] {
            let back = button === prevPage
            button.frame = NSRect(x: back ? 0 : 430, y: 0, width: 110, height: 30)
            button.bezelStyle = .rounded
            button.title = back ? L("‹ Trước", "‹ Previous") : L("Tiếp ›", "Next ›")
            button.target = self
            button.action = #selector(page(_:))
            view.addSubview(button)
        }
        counter.frame = NSRect(x: 110, y: 6, width: 320, height: 20)
        counter.alignment = .center
        view.addSubview(counter)
        reload()
    }
    @objc func change(_ sender: NSPopUpButton) {
        if source.id == target.id, let other = accounts.firstIndex(where: { $0.id == (sender === sourceMenu ? lastTarget : lastSource) }) {
            (sender === sourceMenu ? targetMenu : sourceMenu).selectItem(at: other)
        }
        reload()
    }
    var lastSource = "", lastTarget = ""
    @objc func reverseRoute() {
        let before = sourceMenu.indexOfSelectedItem
        sourceMenu.selectItem(at: targetMenu.indexOfSelectedItem)
        targetMenu.selectItem(at: before)
        reload()
    }
    func reload() {
        loading?.cancel()
        lastSource = source.id; lastTarget = target.id
        direction.stringValue = source.name + "  →  " + target.name
        direction.toolTip = direction.stringValue
        options = []; filtered = []; start = 0; refresh()
        guard source.id != target.id else {
            counter.stringValue = L("Chọn hai tài khoản khác nhau", "Choose two different accounts")
            return
        }
        counter.stringValue = L("Đang tải danh sách…", "Loading…")
        let ids = pair, fetch = request
        loading = Task { [weak self] in
            do {
                let data = try await fetch(["transfer-list"] + ids)
                guard !Task.isCancelled, let self, ids == pair else { return }
                options = try JSONDecoder().decode(TransferCatalog.self, from: data).choices
                applyFilter()
            } catch {
                guard !Task.isCancelled, let self else { return }
                counter.stringValue = L("Không đọc được phiên. Chọn lại nguồn.", "Could not load. Reselect the source.")
                counter.toolTip = error.localizedDescription
            }
        }
    }
    @objc func selectRow(_ sender: NSButton) {
        guard filtered.indices.contains(start + sender.tag) else { return }
        choice = filtered[start + sender.tag]
        for row in rows { row.state = row === sender ? .on : .off }
        next.isEnabled = true
    }
    @objc func page(_ sender: NSButton) {
        start += sender === prevPage ? -pageSize : pageSize
        refresh()
    }
    func controlTextDidChange(_ notification: Notification) { applyFilter() }
    func applyFilter() {
        let query = search.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        let matches = options.filter { query.isEmpty || ($0.label + " " + $0.folder).localizedStandardContains(query) }
        if project {
            let folders = Set(matches.map(\.folder))
            filtered = options.filter { $0.project && folders.contains($0.folder) }
        } else { filtered = matches.filter { !$0.project } }
        start = 0; refresh()
    }
    func control(_ control: NSControl, textView: NSTextView, doCommandBy command: Selector) -> Bool {
        guard command == #selector(NSResponder.moveDown(_:)) || command == #selector(NSResponder.moveUp(_:)) else { return false }
        guard !filtered.isEmpty else { return true }
        let index = choice.flatMap { current in filtered.firstIndex { $0.key == current.key } } ?? -1
        let new = min(filtered.count-1, max(0, index + (command == #selector(NSResponder.moveDown(_:)) ? 1 : -1)))
        if new < start || new >= start + pageSize { start = (new / pageSize) * pageSize; refresh() }
        selectRow(rows[new-start])
        return true
    }
    func refresh() {
        next.isEnabled = false
        choice = nil
        for (i, row) in rows.enumerated() {
            row.state = .off
            row.isHidden = !filtered.indices.contains(start+i)
            paths[i].isHidden = row.isHidden
            if row.isHidden { continue }
            let item = filtered[start+i]
            row.title = item.project ? URL(fileURLWithPath: item.folder).lastPathComponent + " · " + item.label : item.title
            row.font = .systemFont(ofSize: 13, weight: item.project ? .bold : .regular)
            row.toolTip = item.label + "\n" + item.folder
            paths[i].stringValue = item.timestamp + item.folder
        }
        prevPage.isEnabled = start > 0
        nextPage.isEnabled = start + pageSize < filtered.count
        counter.stringValue = filtered.isEmpty ? L("Không có kết quả", "No matches") : "\(start+1)–\(min(start+pageSize,filtered.count)) / \(filtered.count)"
    }
}

@MainActor extension Manager {
    var transferProfiles: [Profile] { profiles.filter { $0.ready && !$0.health.contains(where: \.blocking) } }
    var canTransfer: Bool {
        !working && runtimeReady && !recoveryNeeded && window?.attachedSheet == nil && transferProfiles.count >= 2
    }

    @objc func transferSessions() { chooseTransfer(project: false) }
    @objc func projectHistory() { chooseTransfer(project: true) }
    @objc func transferFrom(_ sender: NSButton) {
        guard profiles.indices.contains(sender.tag) else { return }
        chooseTransfer(project: false, initial: profiles[sender.tag].id)
    }
    private func chooseTransfer(project: Bool, initial: String? = nil) {
        guard canTransfer else { return }
        let accounts = transferProfiles
        showWindow()
        setPhase(.configuring)
        Task {
            defer { setPhase(.idle) }
            let list = NSAlert()
            list.messageText = project ? L("Lịch sử một dự án", "Project history") : L("Chuyển phiên Code", "Transfer Code session")
            list.informativeText = project
                ? L("Chỉ chọn một dự án. Các phiên không thuộc dự án sẽ được bỏ qua.", "Select one project. Unassigned sessions are excluded.")
                : L("Chọn một phiên đã lưu trên máy. Bản gốc được giữ nguyên.", "Choose one local session. The original stays in place.")
            let next = list.addButton(withTitle: L("Xem lại", "Review"))
            let picker = TransferPicker(accounts: accounts, initial: initial, project: project, next: next, request: request)
            list.addButton(withTitle: L("Hủy", "Cancel"))
            list.accessoryView = picker.view
            list.window.initialFirstResponder = picker.search
            let result = await list.beginSheetModal(for: window)
            picker.loading?.cancel()
            await afterHistorySheetDismissal()
            guard result == .alertFirstButtonReturn, let choice = picker.choice else { status.stringValue = L("Đã hủy.", "Cancelled."); return }
            let source = picker.source, target = picker.target
            let direction = source.name + " → " + target.name
            let ids = picker.pair
            var reopen = false
            do {
                let apps = NSRunningApplication.runningApplications(withBundleIdentifier: target.bundleID)
                let confirm = NSAlert()
                confirm.messageText = direction
                confirm.informativeText = choice.label + "\n" + choice.timestamp + choice.folder + "\n\n" +
                    (project ? L("Chỉ chuyển dự án này và bộ nhớ dự án. Bỏ qua phiên đã có.", "Copy this project and its memory only. Existing sessions are skipped.") : L("Giữ nguyên bản gốc. Mở app đích để bạn tiếp tục. Không tự gửi lệnh.", "Keep the original and open the destination. No prompt is sent automatically.")) +
                    (apps.isEmpty ? "" : L("\nHarbor sẽ đóng và mở lại \(target.name). Hãy lưu công việc ở tài khoản đích trước.", "\nHarbor will quit and reopen \(target.name). Save your work there first."))
                confirm.addButton(withTitle: L("Hủy", "Cancel"))
                confirm.addButton(withTitle: project ? L("Sao chép dự án", "Copy project") : L("Chuyển và mở", "Transfer and open"))
                let answer = await confirm.beginSheetModal(for: window)
                await afterHistorySheetDismissal()
                guard answer == .alertSecondButtonReturn else { status.stringValue = L("Đã hủy.", "Cancelled."); return }
                if !apps.isEmpty {
                    setPhase(.closing)
                    for app in apps { _ = app.terminate() }
                    for _ in 0..<150 {
                        if apps.allSatisfy(\.isTerminated) { break }
                        try await Task.sleep(nanoseconds: 200_000_000)
                    }
                    guard apps.allSatisfy(\.isTerminated) else { status.stringValue = L("Chưa đóng được tài khoản đích. Chưa sao chép.", "Destination still open. Nothing copied."); return }
                    reopen = true
                    try await Task.sleep(nanoseconds: 250_000_000)
                }
                setPhase(.importing)
                status.stringValue = direction
                let report = try JSONDecoder().decode(TransferReport.self, from: try await request(["transfer"] + ids + [choice.key]))
                if !project { reopen = true }
                let summary = L("Đã sao chép \(report.copied) phiên · bỏ qua \(report.skipped) phiên · \(report.files) tệp mới · giữ \(report.conflicts) tệp xung đột ở đích.", "Copied \(report.copied) sessions · skipped \(report.skipped) · \(report.files) new files · kept \(report.conflicts) conflicting destination files.")
                recordActivity(.transfer, report.conflicts == 0 ? .succeeded : .needsAttention)
                status.stringValue = direction + "\n" + summary + (project ? "" : "\n" + choice.title)
            } catch {
                status.stringValue = direction + "\n" + error.localizedDescription
                recordActivity(.transfer, .failed)
            }
            var note = status.stringValue
            if reopen {
                let failures = await open([target])
                if !failures.isEmpty { note += "\n" + failures.joined(separator: ", ") }
            }
            if !(await load(showSummary: false)) { note += L("\nCần làm mới.", "\nRefresh needed.") }
            status.stringValue = note
        }
    }
}

struct RemovalPlan: Decodable {
    let name, app, key: String
    let copies: Int
}

@MainActor final class RemovalForm: NSObject, NSTextFieldDelegate {
    let alert = NSAlert()
    let keep = NSButton(radioButtonWithTitle: L("Chỉ gỡ app, giữ hồ sơ", "Remove app only, keep profile"), target: nil, action: nil)
    let purge = NSButton(radioButtonWithTitle: L("Xóa vĩnh viễn app và toàn bộ dữ liệu cục bộ", "Permanently delete app and all local profile data"), target: nil, action: nil)
    let field = NSTextField()
    let name: String
    var permanent: Bool { purge.state == .on }
    var valid: Bool { permanent ? field.stringValue == name : keep.isEnabled && keep.state == .on }

    init(_ plan: RemovalPlan, pending: String?, running: Bool) {
        name = plan.name
        super.init()
        alert.alertStyle = .warning
        alert.messageText = L("Gỡ \(name)?", "Remove \(name)?")
        alert.informativeText = plan.app + (running ? L("\nHãy lưu công việc trước. Harbor sẽ đóng riêng app này.", "\nSave your work first. Harbor will quit this copy.") : "")
        let cancel = alert.addButton(withTitle: L("Hủy", "Cancel"))
        cancel.keyEquivalent = "\r"
        let confirm = alert.addButton(withTitle: L("Gỡ app", "Remove app"))
        confirm.keyEquivalent = ""
        confirm.hasDestructiveAction = true
        let box = NSView(frame: NSRect(x: 0, y: 0, width: 384, height: 250))
        func place(_ view: NSView, _ y: CGFloat, _ height: CGFloat) {
            view.frame = NSRect(x: 0, y: y, width: 384, height: height)
            box.addSubview(view)
        }
        for radio in [keep, purge] {
            radio.target = self
            radio.action = #selector(selectMode(_:))
        }
        keep.isEnabled = pending != "purge" && (plan.copies > 0 || pending == "keep")
        place(keep, 226, 24)
        place(NSTextField(wrappingLabelWithString: L("Gỡ app và các bản sao lưu app. Giữ đăng nhập, phiên Code và cài đặt để cài lại.", "Remove this app and its app backups. Keep sign-in, Code sessions and settings for reinstallation.")), 182, 42)
        place(purge, 153, 24)
        let warning = NSTextField(wrappingLabelWithString: L("Mất toàn bộ phiên Code, thông tin đăng nhập và cài đặt riêng trên máy. Không qua Thùng rác và không thể khôi phục.", "All local Code sessions, sign-in data and settings for this copy will be lost. This bypasses Trash and cannot be undone."))
        warning.textColor = .systemRed
        warning.font = .boldSystemFont(ofSize: 13)
        place(warning, 92, 58)
        place(NSTextField(wrappingLabelWithString: L("Tệp dự án bên ngoài, dữ liệu đám mây và bản đã chuyển sang hồ sơ khác vẫn được giữ.", "External project files, cloud data and copies in other profiles are preserved.")), 48, 42)
        field.placeholderString = L("Nhập \(name) để xóa vĩnh viễn", "Type \(name) to delete permanently")
        field.setAccessibilityLabel(field.placeholderString)
        field.delegate = self
        place(field, 8, 26)
        alert.accessoryView = box
        selectMode(keep.isEnabled ? keep : purge)
    }
    @objc func selectMode(_ sender: NSButton) {
        keep.state = sender === keep ? .on : .off
        purge.state = sender === purge ? .on : .off
        field.stringValue = ""
        field.isEnabled = permanent
        alert.buttons[1].title = permanent ? L("Xóa hẳn", "Delete") : L("Gỡ app", "Remove app")
        alert.buttons[1].isEnabled = valid
        if permanent { field.window?.makeFirstResponder(field) }
    }
    func controlTextDidChange(_ obj: Notification) { alert.buttons[1].isEnabled = valid }
}

@MainActor extension Manager {
    @objc func removeClone(_ sender: NSButton) {
        guard !working, runtimeReady, !recoveryNeeded, profiles.indices.contains(sender.tag), window.attachedSheet == nil else { return }
        let profile = profiles[sender.tag]
        guard !updating.contains(profile.id) else { return }
        setPhase(.configuring)
        Task {
            defer { setPhase(.idle) }
            do {
                let plan = try JSONDecoder().decode(RemovalPlan.self, from: try await request(["remove-preview", profile.id]))
                guard plan.name == profile.name, plan.app == profile.bundle else { throw BackendFailure.incompatible }
                let apps = NSRunningApplication.runningApplications(withBundleIdentifier: profile.bundleID).filter { $0.bundleURL?.path == plan.app }
                let form = RemovalForm(plan, pending: profile.removalPending, running: !apps.isEmpty)
                let answer = await form.alert.beginSheetModal(for: window)
                await afterHistorySheetDismissal()
                guard answer == .alertSecondButtonReturn, form.valid else {
                    status.stringValue = L("Đã hủy. Không xóa dữ liệu.", "Cancelled. No data deleted.")
                    return
                }
                if !apps.isEmpty {
                    setPhase(.closing)
                    for app in apps { _ = app.terminate() }
                    for _ in 0..<150 {
                        if apps.allSatisfy(\.isTerminated) { break }
                        try await Task.sleep(nanoseconds: 200_000_000)
                    }
                    guard apps.allSatisfy(\.isTerminated) else {
                        status.stringValue = L("App vẫn chạy. Chưa gỡ.", "App still running. Nothing removed.")
                        return
                    }
                }
                setPhase(.removing)
                _ = try await request(["remove-profile", profile.id, form.permanent ? "purge" : "keep", plan.key, form.permanent ? form.field.stringValue : plan.name])
                signatureIssues[profile.id] = nil
                guard await load(showSummary: false) else {
                    status.stringValue = L("Đã gỡ. Hãy làm mới danh sách.", "Removed. Refresh the list.")
                    return
                }
                status.stringValue = form.permanent ? L("Đã xóa \(plan.name) và dữ liệu riêng trên máy.", "Deleted \(plan.name) and its local profile.") : L("Đã gỡ \(plan.name). Chọn Cài lại để dùng hồ sơ đã lưu.", "Removed \(plan.name). Choose Reinstall to resume with the saved profile.")
            } catch {
                _ = await load(showSummary: false)
                status.stringValue = error.localizedDescription
            }
        }
    }
}

import AppKit

struct SyncAvailability {
    let isEnabled: Bool
    let explanation: String
    let participantCount: Int

    init(profiles: [Profile], runtimeReady: Bool, recoveryNeeded: Bool, phase: OperationPhase) {
        let ready = profiles.filter(\.ready)
        let participants = ready.filter(\.syncEnabled)
        participantCount = participants.count
        isEnabled = runtimeReady && !recoveryNeeded && !phase.isBusy && participants.count >= 2 && !participants.contains { $0.health.contains(where: \.blocking) }
        if phase.canCancel {
            explanation = L("Chờ Claude trả lời xong. Bạn có thể dừng chờ; lịch sử chưa thay đổi.", "Wait for Claude to finish responding. You can stop waiting; history has not changed.")
        } else if phase == .configuring {
            explanation = L("Hoàn tất hoặc đóng hộp thoại để tiếp tục.", "Finish or close the dialog to continue.")
        } else if phase.isBusy {
            explanation = L("Thao tác đang chạy. Giữ Harbor mở cho đến khi hoàn tất.", "An operation is running. Keep Harbor open until it finishes.")
        } else if !runtimeReady {
            explanation = L("Bấm Làm mới để kết nối lại trước khi thao tác.", "Click Refresh to reconnect before continuing.")
        } else if recoveryNeeded {
            explanation = L("Cần phục hồi giao dịch trước khi đồng bộ. Đóng các bản Claude rồi chọn Kiểm tra.", "Transaction recovery is required before syncing. Close the Claude apps, then choose Check.")
        } else if profiles.isEmpty {
            explanation = L("Thêm tài khoản đầu tiên để bắt đầu.", "Add your first account to get started.")
        } else if participants.contains(where: { $0.health.contains(where: \.blocking) }) {
            explanation = L("Sửa bản Claude bị lỗi hoặc bỏ chọn tài khoản đó trước khi đồng bộ.", "Repair the affected Claude app or deselect that account before syncing.")
        } else if profiles.count < 2 {
            explanation = L("Thêm tài khoản thứ hai để chia sẻ lịch sử Code.", "Add a second account to share Code history.")
        } else if ready.count < 2 {
            explanation = L("Đăng nhập và mở tab Code ở ít nhất hai tài khoản để tiếp tục.", "Sign in and open the Code tab in at least two accounts to continue.")
        } else if participants.count < 2 {
            explanation = L("Chọn Đồng bộ ở ít nhất hai tài khoản sẵn sàng.", "Select Sync for at least two ready accounts.")
        } else {
            explanation = L("Các bản Claude đang chạy sẽ đóng trong lúc ghi, rồi được mở lại. Đăng nhập luôn giữ riêng.", "Running Claude apps will close while changes are written, then reopen. Sign-ins remain separate.")
                + (profiles.contains(where: { $0.syncEnabled && !$0.ready }) ? L(" Tài khoản chưa thiết lập sẽ được bỏ qua.", " Accounts that are not set up will be skipped.") : "")
        }
    }
}

@MainActor enum HarborUI {
    static func label(_ text: String, size: CGFloat = 13, weight: NSFont.Weight = .regular, secondary: Bool = false, wrap: Bool = false) -> NSTextField {
        let label = wrap ? NSTextField(wrappingLabelWithString: text) : NSTextField(labelWithString: text)
        label.font = .systemFont(ofSize: size, weight: weight)
        label.textColor = secondary ? .secondaryLabelColor : .labelColor
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }

    static func stack(_ views: [NSView], vertical: Bool = false, spacing: CGFloat = 12) -> NSStackView {
        let stack = NSStackView(views: views)
        stack.orientation = vertical ? .vertical : .horizontal
        stack.alignment = vertical ? .leading : .centerY
        stack.distribution = .fill
        stack.spacing = spacing
        stack.translatesAutoresizingMaskIntoConstraints = false
        return stack
    }

    static func spacer() -> NSView {
        let view = NSView()
        view.translatesAutoresizingMaskIntoConstraints = false
        view.setContentHuggingPriority(.init(1), for: .horizontal)
        return view
    }

    static func symbol(_ name: String, size: CGFloat = 16, color: NSColor = .secondaryLabelColor) -> NSImageView {
        let image = NSImageView(image: NSImage(systemSymbolName: name, accessibilityDescription: nil) ?? NSImage())
        image.symbolConfiguration = .init(pointSize: size, weight: .medium)
        image.contentTintColor = color
        image.translatesAutoresizingMaskIntoConstraints = false
        image.widthAnchor.constraint(equalToConstant: size).isActive = true
        image.heightAnchor.constraint(equalToConstant: size).isActive = true
        image.setAccessibilityElement(false)
        return image
    }

    static func button(_ button: NSButton, symbol: String? = nil, prominent: Bool = false) {
        button.bezelStyle = .rounded
        button.controlSize = .large
        button.font = .systemFont(ofSize: 13, weight: prominent ? .semibold : .medium)
        button.translatesAutoresizingMaskIntoConstraints = false
        button.heightAnchor.constraint(greaterThanOrEqualToConstant: 32).isActive = true
        button.setContentHuggingPriority(.required, for: .horizontal)
        button.setContentCompressionResistancePriority(.required, for: .horizontal)
        if let symbol {
            button.image = NSImage(systemSymbolName: symbol, accessibilityDescription: nil)
            button.imagePosition = .imageLeading
        }
        if prominent { button.bezelColor = .controlAccentColor }
    }

    static func utilityBar(_ buttons: [NSButton]) -> NSView {
        for button in buttons {
            button.setAccessibilityLabel(button.title)
            button.imagePosition = .imageOnly
            button.isBordered = false
            button.widthAnchor.constraint(equalToConstant: 34).isActive = true
        }
        let strip = stack(buttons, spacing: 2)
        let base = HarborSurface()
        base.radius = 19
        base.border = .clear
        base.fill = .clear
        pin(strip, in: base, inset: 3)
        #if compiler(>=6.2)
        if #available(macOS 26.0, *), !NSWorkspace.shared.accessibilityDisplayShouldReduceTransparency,
           !NSWorkspace.shared.accessibilityDisplayShouldIncreaseContrast {
            let glass = NSGlassEffectView()
            glass.cornerRadius = 19
            glass.contentView = base
            glass.translatesAutoresizingMaskIntoConstraints = false
            glass.widthAnchor.constraint(equalToConstant: CGFloat(36 * buttons.count + 4)).isActive = true
            glass.heightAnchor.constraint(equalToConstant: 38).isActive = true
            return glass
        }
        #endif
        base.fill = .controlBackgroundColor
        base.border = .separatorColor
        return base
    }

    static func pin(_ view: NSView, in parent: NSView, inset: CGFloat = 0) {
        parent.addSubview(view)
        view.translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([
            view.leadingAnchor.constraint(equalTo: parent.leadingAnchor, constant: inset),
            view.trailingAnchor.constraint(equalTo: parent.trailingAnchor, constant: -inset),
            view.topAnchor.constraint(equalTo: parent.topAnchor, constant: inset),
            view.bottomAnchor.constraint(equalTo: parent.bottomAnchor, constant: -inset),
        ])
    }
}

@MainActor class HarborSurface: NSView {
    var fill: NSColor = .controlBackgroundColor
    var border: NSColor = .separatorColor
    var radius: CGFloat = 12
    override func draw(_ dirtyRect: NSRect) {
        let shape = NSBezierPath(roundedRect: bounds.insetBy(dx: 0.5, dy: 0.5), xRadius: radius, yRadius: radius)
        fill.setFill(); shape.fill()
        border.setStroke(); shape.lineWidth = 1; shape.stroke()
    }
    override func viewDidChangeEffectiveAppearance() { super.viewDidChangeEffectiveAppearance(); needsDisplay = true }
}

@MainActor final class HarborBadge: HarborSurface {
    init(text: String, symbol: String, color: NSColor) {
        super.init(frame: .zero)
        fill = color.withAlphaComponent(0.10); border = .clear; radius = 6
        let icon = HarborUI.symbol(symbol, size: 10, color: color)
        let label = HarborUI.label(text, size: 11, weight: .medium)
        let content = HarborUI.stack([icon, label], spacing: 5)
        HarborUI.pin(content, in: self, inset: 6)
        widthAnchor.constraint(equalToConstant: ceil(label.intrinsicContentSize.width) + 27).isActive = true
        setContentHuggingPriority(.required, for: .horizontal)
        setContentCompressionResistancePriority(.required, for: .horizontal)
    }
    required init?(coder: NSCoder) { fatalError("init(coder:) has not been implemented") }
}

@MainActor final class ProfileRowView: NSStackView {
    let profileID: String
    let selected: Bool

    init(profile: Profile, index: Int, target: Manager) {
        profileID = profile.id; selected = profile.running
        super.init(frame: .zero)
        orientation = .horizontal; alignment = .centerY; distribution = .fill; spacing = 7
        edgeInsets = NSEdgeInsets(top: 12, left: 14, bottom: 12, right: 14)
        translatesAutoresizingMaskIntoConstraints = false
        let avatar = HarborSurface()
        let colors: [NSColor] = [.systemBlue, .systemPurple, .systemTeal, .systemOrange, .systemPink, .systemIndigo]
        let color = colors[index % colors.count]
        avatar.fill = color.withAlphaComponent(0.13); avatar.border = .clear; avatar.radius = 13
        let short = profile.name.lowercased().hasPrefix("claude ") ? String(profile.name.dropFirst(7)) : profile.name
        let initials = HarborUI.label(String(short.prefix(3)).uppercased(), size: 13, weight: .bold)
        initials.textColor = .labelColor
        initials.alignment = .center
        initials.setAccessibilityElement(false)
        avatar.addSubview(initials)
        NSLayoutConstraint.activate([avatar.widthAnchor.constraint(equalToConstant: 42), avatar.heightAnchor.constraint(equalToConstant: 42),
            initials.centerXAnchor.constraint(equalTo: avatar.centerXAnchor), initials.centerYAnchor.constraint(equalTo: avatar.centerYAnchor),
            initials.widthAnchor.constraint(lessThanOrEqualToConstant: 40)])
        let title = HarborUI.label(profile.name, size: 15, weight: .semibold)
        title.lineBreakMode = .byTruncatingTail; title.toolTip = profile.name
        title.setContentCompressionResistancePriority(.init(500), for: .horizontal)
        let provider = profile.kind == "magpie" ? L("Magpie · Gateway local", "Magpie · Local gateway") : "Claude Desktop"
        let version = profile.sourceVersion.map { "v" + $0 } ?? provider
        let summary = [version, profile.updateInfo?.state == "current" || profile.updateInfo?.state == "installed" ? nil : profile.updateInfo?.label, profile.ready ? L("\(profile.sessions) phiên", "\(profile.sessions) sessions") : nil].compactMap { $0 }.joined(separator: " · ")
        let meta = HarborUI.label(summary, size: 12, secondary: true)
        meta.setContentCompressionResistancePriority(.init(490), for: .horizontal)
        meta.toolTip = summary
        meta.lineBreakMode = .byTruncatingTail
        let text = HarborUI.stack([title, meta], vertical: true, spacing: 5)
        text.setContentHuggingPriority(.init(1), for: .horizontal)
        let fault = profile.health.first(where: \.blocking)
        if fault == nil, profile.updateInfo?.state == "pending" {
            let install = NSButton(title: profile.running ? L("Thoát và cài…", "Quit and install…") : L("Cài ngay…", "Install now…"), target: target, action: #selector(Manager.installPending(_:)))
            install.tag = index
            install.identifier = .init("install." + profile.id)
            install.setAccessibilityLabel(install.title + " " + profile.name)
            install.toolTip = profile.updateInfo?.version
            install.controlSize = .small
            install.bezelStyle = .rounded
            install.contentTintColor = .controlAccentColor
            text.addArrangedSubview(install)
        }
        if let fault {
            let hint = HarborUI.label(fault.displayText, size: 12, secondary: true, wrap: true)
            hint.maximumNumberOfLines = 2; hint.toolTip = fault.displayText
            text.addArrangedSubview(hint)
            hint.widthAnchor.constraint(equalTo: text.widthAnchor).isActive = true
        } else if !profile.ready {
            let hint = HarborUI.label(L("Đăng nhập, mở Code và tạo một phiên local.", "Sign in, open Code, and create a local session."), size: 12, secondary: true, wrap: true)
            text.addArrangedSubview(hint)
            hint.widthAnchor.constraint(equalTo: text.widthAnchor).isActive = true
        }
        let blocked = profile.health.contains(where: \.blocking)
        let saved = profile.uninstalled == true && profile.removalPending == nil
        let badgeTitle = saved ? L("Đã gỡ", "Removed") : profile.removalPending != nil ? L("Dở dang", "Incomplete") : blocked ? L("Cần sửa", "Needs repair") : (!profile.ready ? L("Cần thiết lập", "Needs setup") : (profile.running ? L("Đang chạy", "Running") : L("Sẵn sàng", "Ready")))
        let badge = HarborBadge(text: badgeTitle, symbol: saved ? "archivebox" : blocked || !profile.ready ? "exclamationmark.circle.fill" : (profile.running ? "circle.fill" : "checkmark.circle.fill"), color: saved ? .secondaryLabelColor : blocked || !profile.ready ? .systemOrange : .systemGreen)
        let chosen = NSButton(checkboxWithTitle: L("Tự cập nhật", "Auto-update"), target: target, action: #selector(Manager.toggleUpdates(_:)))
        chosen.tag = index
        chosen.state = !blocked && (profile.autoUpdate ?? true) ? .on : .off
        chosen.identifier = .init("auto.\(profile.id)")
        chosen.toolTip = L("Kiểm tra mỗi 30 phút. Thoát app bằng ⌘Q để cài.", "Check every 30 minutes. Quit this app with ⌘Q to install.")
        chosen.setAccessibilityLabel(L("Tự cập nhật ", "Auto-update ") + profile.name)
        chosen.widthAnchor.constraint(equalToConstant: 110).isActive = true
        let open = NSButton(title: profile.running ? L("Hiện", "Show") : L("Mở", "Open"), target: target, action: #selector(Manager.openOne(_:)))
        open.tag = index; open.identifier = .init("open.\(profile.id)")
        open.setAccessibilityLabel(open.title + " " + profile.name)
        HarborUI.button(open)
        let badgeBox = NSView()
        badgeBox.translatesAutoresizingMaskIntoConstraints = false
        badgeBox.addSubview(badge)
        badge.translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([badgeBox.widthAnchor.constraint(equalToConstant: 108),
            badge.centerXAnchor.constraint(equalTo: badgeBox.centerXAnchor),badge.centerYAnchor.constraint(equalTo: badgeBox.centerYAnchor)])
        for view in [avatar, text, badgeBox] { addArrangedSubview(view) }
        if blocked {
            let repair = NSButton(title: saved ? L("Cài lại", "Reinstall") : L("Sửa app", "Repair app"), target: target, action: #selector(Manager.repairProfile(_:)))
            repair.tag = index; repair.identifier = .init("repair.\(profile.id)")
            repair.setAccessibilityLabel(saved ? repair.title + " " + profile.name : L("Sửa ", "Repair ") + profile.name)
            HarborUI.button(repair, symbol: saved ? "arrow.down.app" : "wrench")
            let gap = HarborUI.spacer()
            gap.widthAnchor.constraint(equalToConstant: 224).isActive = true
            repair.widthAnchor.constraint(equalToConstant: 116).isActive = true
            addArrangedSubview(gap)
            if profile.removalPending == nil { addArrangedSubview(repair) }
        } else {
            let update = NSButton(title: L("Kiểm tra cập nhật", "Check for updates"), target: target, action: #selector(Manager.updateOne(_:)))
            update.tag = index
            update.identifier = .init("update.\(profile.id)")
            update.toolTip = update.title + " · " + profile.name
            update.setAccessibilityLabel(update.toolTip)
            HarborUI.button(update, symbol: "arrow.down.circle")
            update.imagePosition = .imageOnly
            update.widthAnchor.constraint(equalToConstant: 34).isActive = true
            let handoff = NSButton(title: L("Chuyển", "Transfer"), target: target, action: #selector(Manager.transferFrom(_:)))
            handoff.tag = index
            handoff.identifier = .init("transfer.\(profile.id)")
            handoff.toolTip = L("Chuyển phiên từ ", "Transfer a session from ") + profile.name
            handoff.setAccessibilityLabel(handoff.toolTip)
            HarborUI.button(handoff, symbol: "arrow.right")
            handoff.imagePosition = .imageTrailing
            handoff.widthAnchor.constraint(equalToConstant: 106).isActive = true
            open.widthAnchor.constraint(equalToConstant: 76).isActive = true
            open.toolTip = profile.name + (index < 9 ? " (⌘\(index+1))" : "")
            for view in [chosen, update, handoff, open] { addArrangedSubview(view) }
        }
        let remove = NSButton(title: L("Gỡ hoặc xóa ", "Remove or delete ") + profile.name, target: target, action: #selector(Manager.removeClone(_:)))
        remove.tag = index
        remove.identifier = .init("remove." + profile.id)
        remove.toolTip = remove.title + "…"
        remove.setAccessibilityLabel(remove.title)
        HarborUI.button(remove, symbol: "trash")
        remove.imagePosition = .imageOnly
        remove.isBordered = false
        remove.widthAnchor.constraint(equalToConstant: 32).isActive = true
        addArrangedSubview(remove)
        text.widthAnchor.constraint(greaterThanOrEqualToConstant: 136).isActive = true
        title.widthAnchor.constraint(equalTo: text.widthAnchor).isActive = true
        meta.widthAnchor.constraint(equalTo: text.widthAnchor).isActive = true
        heightAnchor.constraint(greaterThanOrEqualToConstant: 78).isActive = true
        setAccessibilityLabel(profile.name)
    }
    override func draw(_ dirtyRect: NSRect) {
        if selected {
            NSColor.controlAccentColor.withAlphaComponent(0.075).setFill()
            NSBezierPath(roundedRect: bounds, xRadius: 12, yRadius: 12).fill()
        }
        if NSWorkspace.shared.accessibilityDisplayShouldIncreaseContrast {
            NSColor.labelColor.setStroke()
            NSBezierPath(roundedRect: bounds.insetBy(dx: 1, dy: 1), xRadius: 12, yRadius: 12).stroke()
        } else if !selected {
            NSColor.separatorColor.withAlphaComponent(0.35).setFill()
            NSRect(x: 66, y: 0, width: max(0,bounds.width-80), height: 0.5).fill()
        }
    }
    override func viewDidChangeEffectiveAppearance() { super.viewDidChangeEffectiveAppearance(); needsDisplay = true }
    required init?(coder: NSCoder) { fatalError("init(coder:) has not been implemented") }
}

@MainActor final class FlippedStackView: NSStackView {
    override var isFlipped: Bool { true }
}

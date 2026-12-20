import AppKit

@main struct HarborQuickTests {
    @MainActor static func main() throws {
        _ = NSApplication.shared
        let manager = Manager()
        manager.prepareWindow()
        manager.runtimeReady = true
        var profiles = (0..<4).map { i in
            Profile(sourceVersion: "19.39161.4", id: "p" + String(i), name: ["Claude Work", "Claude Studio", "Claude Personal", "Claude Research"][i], kind: "claude", bundle: "/nonexistent", bundleID: "fixture.\(i)", ready: true, running: i == 1, syncEnabled: false, sessions: i * 100, archived: 0, health: i == 2 ? [HealthIssue(profile: "p2", code: "missing_binary", detail: "", blocking: true)] : [])
        }
        profiles[1].updateInfo = UpdateInfo(state: "pending", version: "20.1.0")
        let summary = Summary(profiles: profiles, pending: [], lastSync: nil, issues: [])
        manager.render(summary)
        manager.setPhase(.idle)
        precondition(manager.launchable.count == 3 && manager.canTransfer)
        precondition(manager.healthBanner.isHidden)
        let rows = manager.rows.arrangedSubviews.compactMap { $0 as? ProfileRowView }
        precondition(rows.count == 4)
        let install = rows[1].arrangedSubviews.compactMap { $0 as? NSStackView }.flatMap { $0.arrangedSubviews }.compactMap { $0 as? NSButton }.first
        precondition(install?.action == #selector(Manager.installPending(_:)) && install?.tag == 1)
        precondition(rows[2].arrangedSubviews.compactMap { $0 as? NSButton }.map(\.action) == [#selector(Manager.repairProfile(_:)), #selector(Manager.removeClone(_:))])
        let plan = RemovalPlan(name: "Claude Work", app: "/fixture", key: "fixture", copies: 1)
        let form = RemovalForm(plan, pending: nil, running: true)
        precondition(!form.permanent && form.valid && !form.field.isEnabled)
        form.selectMode(form.purge)
        precondition(!form.valid && !form.alert.buttons[1].isEnabled)
        form.field.stringValue = "Claude work"
        precondition(!form.valid)
        form.field.stringValue = plan.name
        precondition(form.valid)
        form.selectMode(form.keep)
        precondition(form.field.stringValue.isEmpty)
        let retry = RemovalForm(plan, pending: "purge", running: false)
        precondition(retry.permanent && !retry.valid && !retry.keep.isEnabled)
        var saved = profiles[2]
        saved.uninstalled = true
        let row = ProfileRowView(profile: saved, index: 2, target: manager)
        precondition(row.arrangedSubviews.compactMap { $0 as? NSButton }.first?.title == L("Cài lại", "Reinstall"))
        precondition(manager.item.menu!.items.filter { $0.action == #selector(Manager.quickOpen(_:)) }.count == 3)
        manager.render(summary)
        precondition(manager.item.menu!.items.filter { $0.action == #selector(Manager.quickOpen(_:)) }.count == 3)
        for mode in [NSAppearance.Name.aqua, .darkAqua] {
            manager.window.appearance = NSAppearance(named: mode)
            manager.window.setContentSize(NSSize(width: 824, height: 530))
            let view = manager.window.contentView!
            view.wantsLayer = true
            view.layoutSubtreeIfNeeded()
            for row in manager.rows.arrangedSubviews {
                for control in row.subviews where control is NSButton {
                    precondition(control.frame.minX >= 0 && control.frame.maxX <= row.bounds.width+1)
                }
            }
            view.effectiveAppearance.performAsCurrentDrawingAppearance {
                view.layer?.backgroundColor = NSColor.windowBackgroundColor.cgColor
                let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds)!
                view.cacheDisplay(in: view.bounds, to: bitmap)
                let suffix = mode == .aqua ? "light" : "dark"
                try! bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: "dist/home-\(suffix).png"))
            }
        }
        print("HarborQuickTests passed")
    }
}

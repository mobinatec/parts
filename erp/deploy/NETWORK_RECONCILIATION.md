# ERP Docker network reconciliation

Production deployment preserves every existing ERP Docker network. When an existing network has the expected `internal` isolation setting, its live subnet is authoritative and is not changed. The subnet in `network-map.json` is used only when creating a missing network. A mismatch in the `internal` isolation setting remains a hard deployment failure. No existing network is deleted or recreated by this workflow.

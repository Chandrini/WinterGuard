# Network milestone • 18 Dec 2026 • Phase 1C

Member 1 proposal for feature/phase1-virtual-facility. Review and commit pending.
Read with network.md. New physics/network/operations package, ten JSON files
and tests/test_operations.py. Consumes facility v1. No shared contract change.
Offline checks on Python 3.12.16 cover synthetic dispatch, episode gating,
duplicate rejection and human review boundaries. Run python tools/check.py
and python -m physics.network.operations. No live notifications or deployment.
Next review sector mappings with the team and agree on separate authentication,
shift, incident and weather contracts before backend integration.

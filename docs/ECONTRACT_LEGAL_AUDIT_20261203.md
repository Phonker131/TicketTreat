# Legal-technical audit — TicketTreat electronic contracting
3 December 2026. Working review, not licensed Czech counsel opinion. Scope: current private organizer signing code, not legal approval of draft agreement or live operations.
| Issue | Code status / decision |
|---|---|
| Form and intent | Basic electronic assent with two explicit confirmations and fresh TOTP; not advanced/qualified signature; check Czech §§ 561–562 and eIDAS Arts 25–26 |
| Authority and operator offer | Independent reviewer API, actual private evidence reference and pinned legal entity; review underlying mandate, joint representation, offer and receipt under §§ 570, 1745 before release |
| Surprising terms | Display reviewed material conditions and separately accept in one flow; counsel checks §1753 and §2898, actual body/annexes and both translations |
| Integrity | Canonical evidence, hashes, HMAC, append-only SQL, encrypted export; SQL fixed; no independent timestamp or independent storage proof |
| Delivery | PDF queued in transaction; repaired event-notice FK bug; verified unchanged recipient; provider send status does not establish receipt; verify DPA and test actual delivery |
| Privacy | Remove unnecessary internal identifiers from recipient PDF/source; automatic erasure routes evidence to manual review; no blanket permanent retention or refusal; implement purpose-specific legal retention and disposal |
| Access | Owner-only MFA download of prior versions while eligible; after role loss/closure/ban use approved independently verified support process, still not implemented end-to-end |
| Revocation | One-way approval revocation blocks future signing/sales; not termination or retroactive change of already concluded agreement |
| Legal entity change | Match current legal operator against approved identity before signing and live sales; new agreement/transition assessment required |
| Other documents | Founder, collaboration, multi-signer, notarial/special form and qualified signature workflows not implemented; no reuse of organizer endpoint |
## Release decision
NO GO until complete approved CS/EN text and annexes, actual identity and authority, documented offer, GDPR lawful basis and notice/retention, independent protected archive and restore, support access after closure, provider delivery evidence, migration/concurrency/security and frontend tests, formal legal and owner approval. Do not equate electronic signature and identity verification with universal enforceability. Do not treat configured reference as source document.
Sources: https://e-sbirka.gov.cz/sb/2012/89 ; https://eur-lex.europa.eu/eli/reg/2014/910 ; https://eur-lex.europa.eu/eli/reg/2016/679 ; https://e-sbirka.gov.cz/sb/2016/297 .

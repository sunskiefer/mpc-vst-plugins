# Catalog policy (DRAFT, updated 2026-12-12)

The rules for the `open-mpc` organization (see `ORG_MIGRATION.md`). It writes down rules the catalog already applies
(`CATALOG.md`, `catalog/README.md`) and adds the governance an organization implies. Items marked **DECIDE** are open, each with a
suggestion; nothing here is in force until the owners adopt it (a PR that removes "DRAFT" from the title).

## What this project is
- A community-run catalog and toolkit for VST2 plugins on Akai MPC OS standalone devices and Force: where people find, install,
  port, skin and publish them. New plugins can be built with Akai's own plugin SDK (MPC OS 3.10.1 and later) or with this
  repo's tools; both list the same way.
- **Not affiliated with, endorsed by or sponsored by Akai Professional, inMusic or Steinberg.** Product and company names are
  used only to say what the software works with. **DECIDE:** keep this wording, or Akai's preferred wording if they ask for one
  (suggested: keep it; it is already in the site footer).
- Listing is not a security review. Nobody reads each plugin's code; install only from developers you trust. Plugins run inside
  MPC and installers run as root on the device, so the checks below exist to limit damage, not to guarantee safety.

## What can be listed
These rules are for the catalog proper: what Plugin Manager and the installers offer. Paid plugins can only be listed as links,
under "Other sources" below. Free closed-source plugins are links too, unless they qualify for the section below
("Free closed-source plugins in Plugin Manager").

- **Public source, under an SPDX open licence.** A licence that limits use (for example non-commercial) is accepted only as
  `"source_available": true`: the source must be public, and the card shows a "Restricted use" badge so nobody mistakes it
  for open source. This is what the catalog already does (`tools/catalog_build.py`, `catalog/README.md`; the JV-880's MAME
  licence is the example); an earlier draft of this file said `source_available` was not accepted, which did not match.
  Build-yourself entries still need a true open licence. A restricted licence gives the author a basis to object to resale;
  it does not prevent it. Decided 2026-09-29.
- **No closed binaries** (the one exception: "Free closed-source plugins in Plugin Manager" below) **and no copyrighted ROMs or firmware.** A plugin that needs the user's own ROMs says so (`user_files`) and
  ships none; a port that needs the user's own firmware to build lists as *build-yourself*: source and a build command, no download.
- **Abandonware (a narrow exception, decided by a maintainer for each listing; proposed 2026-12-09, **DECIDE**: adopt or drop).** A
  plugin that embeds third-party code with no licence at all, from a product whose publisher no longer exists or no longer sells or
  supports it, may be listed as `"source_available": true` (the "Restricted use" badge) when all of these hold:
  - the summary says plainly that the engine is unlicensed abandonware and names it;
  - the repo publishes the complete source of the released binary and credits the original work and any reconstruction in the zip
    and the README;
  - the author gives evidence that the publisher is gone (a sales page or a statement of the current rights holder), because the
    author's own claim is not evidence;
  - it carries no firmware, ROMs or samples from a product still on sale, and no other company's branding;
  - a rights holder's objection means delisting at once (the yank rules below apply).
  It is not a general permission for freeware or "free for personal use": those stay a licence doubt, and a reviewer never approves
  one. Build-yourself is unchanged (a true open licence is still required). No new entry field: the badge and the summary carry it.
- **No other company's branding** in skins, screenshots or plugin names: no manufacturer names, logos or wordmarks, no
  logo-bearing panel art. "X-style" is fine; implying the maker's endorsement is not.
- **Lighter checks where the install is only a folder copy (MPC OS 3.10.1+).** On 3.10.1 a plugin installs as a
  `VST2 Plugins/<Manufacturer> - VST - <Name>/` folder with no `install.sh` and no `MPC.settings` edit (NOTES.md, 2026-10-31,
  device). For entries installed only that way the root-installer checks (canonical `install.sh`) need not apply. Public source,
  licence, branding, a shown checksum and yanking apply to every entry; MPC OS 2.x to 3.10.0 and devices with External Plugin
  Support off still use the installer. **DECIDE:** whether to relax those checks (suggested: yes, for open-source entries; the
  closed-source section below is the same idea for free closed plugins).
- **A release must be catalog-conformant** (`mpc-plugin.json` from `tools/release.py`, `catalog_check.py` OK). Releases made with
  the shared release workflow are; a plugin made with Akai's SDK is listed through the same checks.
- Authors keep their own repos. Listing does not require moving a repo into the organization.

## Free closed-source plugins in Plugin Manager (adopted 2026-12-13)
Free plugins whose source is private, listed in Plugin Manager with a clear "Closed source" mark, and installed only after the
user accepts a warning each time.
Raised by a developer in issue #1476 (now discussion #1548). Design: `docs/CLOSED_SOURCE.md`.

- **Why we list them (2026-12-20).** A growing group of established developers want to share free plugins without publishing
  their source, to protect their work. Listing them in the same catalog as open-source plugins helps both: users find everything
  in one place, and newer developers' plugins sit beside proven ones. As the common plugin types fill up, more of what is new will
  come from developers who want that protection. We allow it on one condition: the user always knows what they are installing.

- **Why the checks can be lighter.** The catalog's checks exist because plugins run inside MPC and installers run as root. Here
  the user is told plainly, before each install, that nobody outside the developer can read the code, and chooses to take that
  risk. The checks below are the ones that still protect the people who install, the project, or other developers.
- **What qualifies:**
  - free to download and use (paid plugins stay links under "Other sources");
  - original code, or code whose licence allows closed distribution, with any licence notices it requires. No closed binary built
    from GPL or AGPL code, unless the copyright holder has given permission (2026-12-23);
  - released as an Akai SDK zip (`*-mpc-sdk.zip`, one `<Maker> - VST - <Name>/` folder with a `plugin.json`) on a public GitHub
    repo's releases. The repo may hold no source. OpenMPC converts the zip with its own installer (`tools/sdk_release.py`), so
    the developer ships no install script and nothing of theirs runs as root outside MPC;
  - built for 32-bit (`file32`: Gen1 MPCs and the Force), 64-bit (`file64`: Gen2) or both. Neither is required on its own, and a
    plugin is offered only on the devices it has a build for;
  - from a developer with a **track record** (2026-12-20), shown by any one of:
    - 2 or more plugins of theirs in the catalog proper (`catalog/plugins/`, open or source-available), or
    - a plugin of theirs (open, closed or paid) released publicly, anywhere, 2 months or more before the PR, with a link to it, or
    - a maintainer vouching for them in the PR.

    A developer with none of these may list **one** closed plugin. A second can be added once that one has been listed 30 days
    with no unresolved problem (an open bug issue about it, a yank or a security report), and the rule then no longer applies to
    them. The aim is to stop an unknown account listing many closed plugins at once, not to keep established developers out;
    open plugins are not required, since many developers this section is for have none. Entries listed before 2026-12-20 are
    not affected;
  - submitted by its developer: the PR comes from the owner of the release repo or someone who can write to it, or the owner
    confirms it in that repo. Submitting gives OpenMPC permission to host the files, so nobody else can give it;
  - with a way to report problems: issues enabled on the release repo, or a contact on the entry's `homepage`;
  - an instrument or effect only: no addins, no OS patches, no alternative OSes;
  - offered only on MPC OS 3.10.1+ with External Plugin Support on, where an install is a folder copy into `VST2 Plugins`.
- **What a reviewer checks:** one reviewed PR adding `catalog/closed/<id>.json` (not `catalog/plugins/`), as for any entry. The
  reviewer checks **branding** only (no other company's names, logos or wordmarks; the same rule as the catalog proper) and that
  the entry qualifies. Not checked at review (an audit may look at them, see below): the licence text, the source, whether the
  code is original, and the reviewed-flags step (`flags_reviewed`).
- **Audits (2026-12-23).** Users can't read the code of a closed plugin, so OpenMPC may audit any listed or submitted one, at any
  time, to check that it follows this policy. An audit may compare the released files with open-source plugins, look at what the
  binary imports and run it in a sandbox. Submitting an entry gives permission for this. It is not a full code review or a safety
  guarantee, and the "Closed source" badge and warning stay. If something needs explaining, the developer is asked in private first
  and may be asked to show where the code or samples came from. They never have to publish their source. A pending PR can wait for
  the answer, and a confirmed problem follows "Yanking and delisting" below.
- **What stays automatic and always applies:**
  - the zip must pass `catalog_check.py` (right CPU type, a loadable binary, a valid `plugin.json`);
  - each version's checksum is recorded and shown, and Plugin Manager refuses a download that does not match;
  - risky calls the binary imports (network, running programs, changing the system) are shown on the card, not reviewed;
  - any maintainer can yank a version or delist the entry, at once for a security problem.
- **Support:** a plugin broken by an MPC OS update is fixed within 30 days of being reported, or the entry says it does not work
  on that MPC OS (it is not removed). The developer says when a plugin is discontinued, and can have it delisted at any time.
- **No third-party firmware, ROMs or samples without the rights**, as in the catalog proper. The converted zip is hosted on
  OpenMPC's own `sdk-converted` release, so OpenMPC would be distributing them. Submitting the entry counts as the developer's
  permission for that hosting; the entry says so.
- **What users see:**
  - closed plugins are listed with the others in Plugin Manager's browse list; every closed card carries a "Closed source"
    badge, on every tab, so it is never mistaken for an open-source one;
  - a source filter, **All / Open / Closed**, sits next to the kind filter, for narrowing the list only; it starts on All;
  - installing a closed plugin shows a warning that must be answered (wording in `docs/CLOSED_SOURCE.md`), every time; there
    is no setting to turn it off;
  - the website lists them in the catalog with the same badge and filter, and the same warning before its install steps.
  - the community signals (likes and Works for me, 2026-12-20) show on closed cards as on any other. They say how other people
    have found a plugin, not that it is safe: a plugin can work well and still do something it should not. Nothing on the card or
    the site presents them as a safety check, and the warning is shown whatever the counts are.
- **Never in `catalog.json`.** These entries go in a separate feed (`catalog-closed.json`) that only a Plugin Manager that shows the
  badge and the warning reads. Every Plugin Manager, installer, desktop app and stick already in use reads `catalog.json` and has no warning to
  show, so it must never see them (the compatibility rule under "Review and merging").
- **Not at first:** the desktop app and the USB stick do not offer them (they read `catalog.json` only). **DECIDE:** whether
  they do later, with the same filter and warning.

## Other sources: closed-source and paid plugins (listings)
A separate section of the site for plugins and launcher apps that their developers host and sell themselves. **Advertisement only:** a listing is
a card that links to the developer's own site. OpenMPC takes no money, issues no licences, hosts no files and installs nothing;
Plugin Manager, the installers and `catalog.json` never carry a listing. Free closed-source plugins are listed here too.
- **Eligible:** original code, or code whose licence allows closed or commercial distribution. No closed binary built from GPL
  code (a GPL plugin with public source belongs in the catalog proper). An open-source plugin belongs in the catalog proper, not here.
- **Same content rules as the catalog proper:** no ROM or firmware dependence, no bundled third-party samples or banks without the
  rights, no other company's branding. A plugin uses only the public MPC plugin interfaces (no OS patching); addins and
  alternative OSes are not listed here.
- **Launcher apps** (2026-12-30): a closed or paid app that runs from a `Launchers` folder can be listed as a link. It is never
  installed by Plugin Manager. It changes no MPC program or system file, puts back the settings it changes while it runs, and
  its summary says what it does on the device (for example that it stops the MPC software while open, or changes CPU speed).
  The card says it runs as root and is not checked.
- **The developer:**
  - answers the support contact on the listing within the time it states (14 days at most) for a paid listing;
  - fixes a plugin broken by an MPC OS update within 30 days, or the listing is marked as not working on that MPC OS (not removed);
  - states the refund policy on the shop page;
  - may use a licence key that needs a connection to activate or renew; the listing's summary then says so, including how often
    (2026-12-29; before this, activation had to work offline on the device);
  - says when a plugin is discontinued; the listing then says so, for people who already bought it.
- **OpenMPC:**
  - listing is free;
  - a listing PR is always handed to a maintainer (`docs/CATALOG_REVIEW.md`); a maintainer who sells a plugin does not review
    their own listing;
  - a listing is delisted for breaking these rules, with the reason in a public issue or PR;
  - the site says purchases and support are between the buyer and the developer, and that OpenMPC has not reviewed the files.
- **DECIDE:**
  - adopt this section (suggested: yes);
  - whether maintainers test listed plugins on a device and show it on the card, and on which devices (suggested: later, once
    there are listings; until then cards show the developer's own device claim only);
  - how long before a listing whose developer stops answering is delisted (suggested: the same deadline as for the catalog proper).

## Review and merging
- A new plugin needs one reviewed pull request adding `catalog/plugins/<id>.json`. Later releases are discovered and
  validated automatically; a version that fails validation is hidden and opens an issue.
- **Who may merge:** maintainers with write access, listed in `MAINTAINERS` (with the owners). A maintainer does not merge their
  own plugin's first entry, or their own change to the tools, without a second maintainer's review.
- **Review queue** (2026-12-29, for every author but owners, members and collaborators): each author has up to 10 new plugins
  in review at once, the oldest first; the next moves up when one is merged or closed. We aim to work through 10 per developer a
  week. The catalog PR bot labels the rest `over-limit`; they wait, and the label comes off by itself. A pull request waiting on its
  author takes no place, and updates to a listed entry never count. Pull requests opened from 2026-12-30 also get one note.
  Maintainers can make an exception (`cap-exempt`).
- Tiers are *Verified* (tested on real hardware and recorded in `tested.json`; the card says which generation and whether on
  MPC OS 3.10.1), *Listed* (passed automatic checks) and *Experimental* (new or unproven; hidden by default).
- Third-party workflow references to this repo's reusable workflows are pinned by commit; changing them is a reviewed PR.
- A change to the catalog's format is checked against the Plugin Managers and installers already in use (`tools/compat/run.sh`)
  before it merges: users who have not updated must see the same plugins.

## Yanking and delisting
- Any maintainer may yank a release by adding `"<id>@<version>"` (or `"<id>@*"`) to `catalog/yanked.json`. It stays listed
  as yanked and is never offered as latest. Reasons: a release that breaks loading on a device, a licence or branding
  problem, or a security problem.
- A plugin is delisted for a branding or licence violation, or an author who doesn't respond, after a public issue and a stated
  deadline. **DECIDE:** how long (suggested: 14 days; a security problem is yanked at once, without waiting). The author is told
  in the issue; the decision and reason are public.
- Authors may ask to be removed at any time; maintainers remove the entry in a PR.

## Security
- Report a vulnerability in the catalog, the Plugin Manager or the installer, or a malicious or unsafe plugin, privately through
  GitHub: **Security → Report a vulnerability** on `open-mpc/mpc-vst-plugins` (private vulnerability reporting; **owner to
  enable**, off as of 2026-11-03). Please don't open a public issue for these.
- A maintainer yanks first, then investigates, then says publicly what happened once users are safe.
- Maintainers: 2FA required on every account with write access (organization setting, on since 2026-10-20).

## Governance
- The organization has at least two owners at all times (one owner as of 2026-11-03: the second is added after launch).
- Owners and maintainers act as volunteers; decisions are made in public issues or PRs where practical.
- Rules change by a PR to this file approved by two maintainers (one of them an owner). **DECIDE:** adopt this (suggested: yes).

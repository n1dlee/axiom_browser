# ONCA Sync

ONCA Sync uses Google only for identity and a private Drive `appDataFolder`.
It does not call the private Chrome Sync API and never opens Chrome cookies,
passwords, payment data, or active authentication tokens.

## One-time Google configuration

1. Create or select a project in Google Cloud Console.
2. Enable **Google Drive API**.
3. Configure the OAuth consent screen and add the account as a test user while
   the application remains in testing.
4. Create an OAuth client whose application type is **Desktop app**.
5. Download the client JSON.
6. In ONCA, open **Settings → Sync → Import OAuth JSON**, then connect.

The desktop client identifier and refresh token are stored under the current
Windows user with DPAPI. Authorization uses a system browser, PKCE, a random
loopback port, and a cryptographically random `state` value.

## Synced data

- Bookmarks and Quick Access metadata. Favicons are refetched locally.
- Selected browser preferences. Machine-local paths are excluded.
- Open tab metadata grouped by ONCA device.
- History only when explicitly enabled; it is disabled by default.
- Extension identifiers, versions, and enabled states. Extension code is never
  uploaded and remote extensions are never installed automatically.

Each remote document is bounded to 8 MB.

## Simultaneous syncs

Drive API v3 has no ETags or conditional updates, so ONCA never overwrites a
sync file. Every sync creates a new `axiom-sync-v2.json` whose private
`appProperties` name the versions it was built from:

- if two devices sync at the same moment, both versions stay in Drive and the
  next sync on any device merges them against their common ancestor;
- if that ancestor is gone, both versions are combined and nothing is deleted;
- every document carries a clock with the newest write number of each device,
  which tells whether the cloud already includes what this device sent; numbers
  are stored before the upload and never repeat, even if the system clock is
  set back;
- superseded versions are deleted 15 minutes after a newer one appears.

A single `axiom-sync-v1.json` from an earlier build is read as the first version.

## Conflict policy

ONCA keeps a local base snapshot from the last successful sync and performs a
three-way merge:

- a change made on only one side wins;
- independent settings changes are combined;
- bookmark and history deletions propagate when the other side is unchanged;
- simultaneous edits to the same scalar retain the current device's value and
  are reported in the sync status;
- open tabs and extension metadata remain grouped by device.

The base snapshot is saved only after a result has been applied locally. It is
used only if the cloud already includes that result and only for sections that
took part in the previous sync. After an account change, erased cloud data or a
newly enabled section, or when the local bookmarks file was damaged, both sides
are combined, so nothing is deleted. A section that is switched off is neither
uploaded nor changed in the cloud.

History sync exchanges the newest 5,000 visits. Older visits stay on the device
and are never treated as deletions.

## Chrome import

Settings → Sync includes a preview-first importer. It discovers `Default` and
`Profile *` directories inside Chrome's user-data root. The user chooses a
profile and data categories before ONCA reads anything. The importer copies
the locked History database to a temporary directory, reads it there, validates
URL schemes, merges duplicates, and removes the temporary copy afterward.

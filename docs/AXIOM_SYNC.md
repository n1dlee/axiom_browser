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

The remote document is bounded to 8 MB. Updates use Drive ETags so a concurrent
device update causes a reload and merge instead of a blind overwrite.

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
used only for the same Drive file and only for sections that took part in the
previous sync. After an account change, a missing remote file or a newly
enabled section, or when the local bookmarks file was damaged, both sides are combined, so nothing is deleted. A section that
is switched off is neither uploaded nor changed in the cloud.

History sync exchanges the newest 5,000 visits. Older visits stay on the device
and are never treated as deletions.

## Chrome import

Settings → Sync includes a preview-first importer. It discovers `Default` and
`Profile *` directories inside Chrome's user-data root. The user chooses a
profile and data categories before ONCA reads anything. The importer copies
the locked History database to a temporary directory, reads it there, validates
URL schemes, merges duplicates, and removes the temporary copy afterward.

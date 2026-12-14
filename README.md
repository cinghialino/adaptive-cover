# Adaptive Cover — measured-light curtains

A maintained fork of [basbruss/adaptive-cover](https://github.com/basbruss/adaptive-cover), based on upstream release `v1.4.8`. It retains the `adaptive_cover` domain and existing entity identities.

This release includes a measured-light adapter for curtains that draw sideways, functional group Open/Close/Stop/position controls, real motor feedback, synchronized automatic/security controls, and endpoint-tolerance handling. Household settings and credentials do not belong in this repository.

## Install and update

Add `cinghialino/adaptive-cover` as a custom Integration repository in Home Assistant Marketplace. Install a published release, not an unreviewed development branch. The default `maintained` branch is the release branch.

Existing installations from another repository need a careful source migration: Marketplace protects integration directories owned by another installed repository. Do not uninstall an in-use integration just to switch sources; preserve configuration and entity IDs first.

This fork publishes its own tested versions. Upstream changes are reviewed and merged before a new release is published; upstream releases do not overwrite this fork automatically. Home Assistant compatibility still requires maintenance.

## Measured-light mode

In a regular cover entry's Automation options, configure:

- `position_entity`: a numeric sensor (0–100) providing the desired daytime opening. This enables the curtain adapter; the roller-blind geometry position is then unused.
- `lux_entity`: an illuminance sensor; unavailable or stale light data pauses ordinary daytime adjustments.
- `pause_entities`: input booleans that pause automatic movement when on, such as guest and nap modes.
- `manual_timer`: an existing timer used for a 30-minute manual hold.
- `opening_presence_entity`: optional person entity required to be home before ordinary daytime opening.
- `presence_entity`: occupancy for security; a home-zone count greater than zero means someone is home. Unknown occupancy does not force a security closure.
- `morning_time`, `morning_position`, `start_time`, and `sunset_position`: the opening schedule and night privacy position.

The supplied position sensor can combine sun exposure and measured lux with hysteresis. These preferences belong in Home Assistant configuration, not in the integration source.

Security closes to 0% when enabled, automatic control is on, and nobody is home. Guest, nap and manual holds take priority. Auto explicitly resumes normal control and clears the manual hold. Stop cancels queued movement and delayed retries.

Ordinary targets require one minute of stability before shading or five minutes before reopening, with the configured minimum movement interval. Motor commands are serialized with a three-second gap and one delayed retry for incomplete movement. Small endpoint rounding does not cause repeated close commands.

## Development

The focused regression suite runs without a Home Assistant installation:

```sh
python tests/test_policy.py
python tests/test_adapter.py
```

The inherited upstream `tests/hub` suite requires a Home Assistant/pytest development environment; it is not part of the lightweight adapter suite. CI also checks Python syntax and release packaging.

To build the Marketplace archive:

```sh
python scripts/build_release.py
```

Publish a new `v*` tag on `maintained` only after reviewing the diff and passing tests. The release workflow builds the archive after the same checks and publishes it as a GitHub release asset. Never enable automatic upstream merges or automatic production deployment.

Original license and copyright are retained. See [LICENSE](LICENSE).

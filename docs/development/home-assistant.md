# Home Assistant mechanics that cost time

Read this before changing the config or options flows, the entities, the
recorder access, the store or anything that listens to Home Assistant events.
It records the mechanics that are easy to get wrong, with the reason the code
looks the way it does.

- **The installation location is stored per service.** Home Assistant's
  coordinates are only the prefilled default of the setup form; the field is
  required, and an entry without stored coordinates fails setup with
  `location_missing`.
- **Download links in dialogs.** A config flow renders its description as
  markdown, and the frontend routes every click on a *same-origin* anchor that has
  no `target` to an in-app route (`layouts/home-assistant.ts` installs the global
  click handler, `common/dom/is-navigation-click.ts` skips anchors with `target`,
  `download` or `rel="external"`). A plain `[name](/api/...)` or even an absolute
  `[name](http://host:8123/api/...)` therefore lands on the dashboard. Always build
  these links with `http.download_link`, which emits `<a target="_blank">`. The
  markdown sanitiser (`js-xss` defaults) keeps `target` on `a` but drops `rel`, and
  browsers imply `noopener` for `target="_blank"` since 2021. File names and paths
  in the text go through `http.markdown_text`, because marked styles `_`, `*`,
  backticks and brackets.

- `FileSelector` returns the **UUID of an upload**, not a path;
  `process_uploaded_file(self.hass, upload_id)` yields a temporary `Path` that
  disappears after the context → copy it to the process temp directory first
  (`tempfile.mkstemp`). The upload flow passes `cleanup=True` and the importer
  removes the copy in every outcome: success, failure and cancellation. Nothing
  is copied into `/config`.
- Recorder queries **must** run through
  `get_instance(hass).async_add_executor_job`; `hass.async_add_executor_job`
  triggers the warning "accesses the database without the database executor" and
  is slower. `state_changes_during_period` and `statistics_during_period` open
  their own session.
- `purge_keep_days` lives at `get_instance(hass).keep_days` (used for the
  retention text in the wizard).
- Long term statistics only exist for sensors with a `state_class`; an hourly
  value is placed at the bucket midpoint (±7.5° azimuth blur) and counted as such.
- The sampler deduplicates via `state.last_changed` **and** keeps
  `SAMPLE_MIN_SPACING` (60 s): the sun cannot change a cell more than once a
  minute, further values would only inflate the counter. There is deliberately no
  user setting for this.
- The image entity rotates token and PNG at most every `IMAGE_THROTTLE` (30 s); a
  running import changes the data every second otherwise (the visible flicker).
- Update listeners are **coroutines** since HA 2026.10: HA wraps the return value
  in `async_create_task`. A `@callback` listener returning `None` raises
  `TypeError: a coroutine was expected`.
- Reconfigure flows must not schedule their own reload since 2026.12 when the
  integration registers an update listener: write the data and let the listener
  reload (`async_update_entry` + `async_abort("reconfigure_successful")`). A
  repaired entry that failed before registering its listener has no listener, so
  its reconfigure flow schedules the one reload itself.
- `process_uploaded_file` must run including its `with` block in the executor,
  otherwise Home Assistant deletes the upload on the event loop.
- Statistics fill only the hours without raw data: an `elif` over the whole day
  chunk is wrong because days at the purge boundary are only partly retained.
- Saving goes through `Store.async_delay_save(..., 60)` plus `async_save()` on
  unload. `Store` runs a `data_func` **in a worker thread** when
  `serialize_in_event_loop=False`, so such a callable must be pure and read only
  the snapshot taken on the loop - never `self.heatmap` (a sample may land while
  zlib works). Thus `_snapshot()` copies and `_encode()` is the static payload
  builder; both saves share it.
- **No prose inside placeholders.** Flow texts and notifications belong in the
  translations; placeholders carry data only (entity id, number, date, `120×32`,
  `-`, download link). `tests/test_flow_texts.py` enforces that with patterns.
- **Dates in flow descriptions stay neutral ISO** (`YYYY-MM-DD` and
  `YYYY-MM-DD, HH:MM` in the instance time zone). The frontend inserts
  description placeholders verbatim: it localizes labels and date pickers per
  user profile, but not dates inside placeholder text. The profile's
  `date_format` lives in frontend user data and flows carry no user id, so
  `hass.config.language` would show an unexpected locale in mixed-language
  profiles. Image labels and notifications remain instance-language by design.
- `async_show_form` sends only `step_id` and `description_placeholders`; the
  frontend formats the translated description client side with formatjs. After
  deploying new flow texts a stale browser tab keeps showing the old strings
  together with the new placeholders and reports
  "Translation [formatjs Error: MISSING_VALUE]" - reload the page (`Cmd+Shift+R`)
  before believing a translation is broken on disk.
- `async_show_menu` does not interpolate placeholders in its `title`: a
  `{name}` title renders a format error. Keep the menu title fixed and put the
  service name in the description (`description_placeholders`); the contract
  test pins that split.
- `frontend.add_extra_js_url` loads the card module directly into the frontend;
  it does not create a Lovelace resource entry, so Settings → Dashboards →
  Resources stays unchanged while the card works.
- Notifications: `messages.message/title` read the integration's own
  `notifications/<language>.json`, and `messages.exception` reads
  `translations/<language>.json`, because `persistent_notification` has no
  `translation_key` and hassfest rejects a custom category inside the HA
  translation files. They are coroutines and load the files through the executor:
  reading them on the event loop trips Home Assistant's blocking-call detector
  (seen on the live instance). Parsed documents are cached per language on the
  instance; missing languages and files that are not an object are remembered so
  the fallback probes only once.
- The update listener reloads only when `SpotOfShadeConfig` really changed —
  bookkeeping writes (clearing the initial-import marker) must not trigger a
  reload, otherwise it kills the running import.
- Every service field must be declared in `services.yaml` (a test compares it
  with the voluptuous schemas), otherwise the UI form cannot set it.
- Tests: `tests/conftest.py` registers the integration directory as the package
  `spot_of_shade` so the Home Assistant free modules stay importable without
  `homeassistant`. Tests that need Home Assistant (modules importing `HomeAssistant` or `hass`
  fixtures, with shared helpers in `tests/support.py`) need
  `pytest-homeassistant-custom-component`; the merge-policy tests need only
  `astral` for `SunPositioner`.

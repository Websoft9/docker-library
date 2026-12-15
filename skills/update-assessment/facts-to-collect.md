# Facts To Collect

Repository facts:

- default `edition[].version[]` entry and effective Compose image from `libs app-info`
- current upstream source from `upstream.image`
- current compose image references
- current database and runtime requirements
- current cadence and update policy

Upstream facts:

- latest stable release
- latest patch in the current tracked branch
- security fix notes
- upgrade notes or compatibility notes

Database facts (when the app depends on a database):

- current bundled DB image and effective tag from `libs app-info` and `libs app-drift`
- vendor-tested DB bounds from official release notes or documentation, not service connection declarations
- engine lifecycle tracks and EOL from `metadata/db-lifecycle.json`
- vendor-tested DB upper bound from release notes or official docs (prose, AI-only)

Assessment focus:

- whether the repo already floats on `x.x`
- whether a patch release requires any repo change at all
- whether a major update is package-clear enough for `auto-update`, or needs `review-first` because of `manual-major` policy or package-side ambiguity
- whether the current DB version is EOL'd or below the best LTS candidate

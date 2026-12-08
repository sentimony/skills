# Changelog

All notable changes to this skill will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Each heading ends with the repository release that shipped the version.

## [0.0.2] - 2026-12-08 - [0.0.122]

### Changed

1. The transition table routes clean cross-agent reviews through intake before execution
   or verification (skills-aiassist#295).

## [0.0.1] - 2026-12-02 - [0.0.120]

### Added

1. Index of the skills plugin workflow (skillflow): the order of its skills, a transition table from each result to the next skill, and the mapping of review consequence types (`verification`, `spec change`, `plan change`) to skills (ihororlovskyi/skills-aiassist#241).

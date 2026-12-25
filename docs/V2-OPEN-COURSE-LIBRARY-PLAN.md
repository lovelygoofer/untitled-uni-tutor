# Version 2.0 — Open Course Library Plan

**Status:** Proposed direction  
**Target:** Version 2.0  
**Current baseline:** Version 1.0  
**Purpose:** Record the next major product direction so it is not lost between development cycles.

## 1. Vision

Expand Untitled Uni Tutor beyond a single course-source workflow into a broader **library of open university courses**.

Users should be able to discover and add courses from multiple reputable open-course providers, then study them inside the same local-first workspace. A course should bring together as much of its original academic structure as the source makes available:

- Full course syllabus and course information.
- Lecture notes, readings, videos and other learning resources.
- Assignments, problem sets, projects and exams where published.
- Source links, instructor/institution attribution and resource-level licensing information.

The goal is not simply to collect links. It is to make openly available university courses easier to organize and follow as coherent courses, while preserving the structure and provenance of the original material.

## 2. Reference providers

**Open Yale Courses** is an initial reference point for the kind of complete, institution-authored course experience we want to support.

The platform should be designed to accommodate multiple providers over time, rather than hard-coding the product around MIT OpenCourseWare. Potential sources to evaluate include:

- Open Yale Courses.
- MIT OpenCourseWare (existing integration).
- Other universities' official open-course collections.
- Other reputable open educational resource repositories, where their course structure and reuse terms are clear.

These are candidate sources, not a promise that every provider exposes the same kinds of materials or permits the same forms of reuse. Each source must be evaluated individually.

## 3. Core product experience

A future user flow should look roughly like this:

1. **Discover:** Browse or search a unified catalogue of courses across supported providers.
2. **Inspect:** Open a course preview showing institution, course title, instructor, description, level, topics, syllabus, available resources, assignments and rights information.
3. **Add course:** Import the course structure and metadata into the user's local library.
4. **Choose materials:** Select which eligible resources to download. Keep external or restricted resources as links when local copying is not permitted.
5. **Study:** Use the existing course workspace for syllabus planning, resources, assignments, submissions, progress and optional AI-assisted study tools.

The library should make it clear which parts of a course are available locally, which remain external links, and which expected sections are unavailable from the source.

## 4. Course data requirements

Create a provider-independent course model that can represent, where available:

- Provider and institution.
- Course title, identifier, edition/version and canonical source URL.
- Instructor(s), description, subject, level and language.
- Syllabus, learning objectives, prerequisites and schedule.
- Sections, weeks, lectures or other course units.
- Resources attached to the relevant course unit.
- Assignments, problem sets, projects, exams and due-date information when published.
- Solutions, answer keys and grading rubrics only when the source actually provides them.
- Attribution, source URLs, license notices and rights status for each resource.
- Import timestamp, source version/fingerprint and import diagnostics.

Do not manufacture missing course details. Preserve the source's original structure and wording where appropriate, and distinguish unavailable information from information that was not published.

## 5. Provider integration approach

Use a provider-adapter architecture:

- Define a common internal representation for courses, course units, resources and assignments.
- Implement a separate adapter for each supported provider.
- Let each adapter translate the provider's public course structure into the common representation.
- Preserve original provider identifiers and canonical URLs so imported records remain traceable.
- Keep provider-specific fields when necessary instead of forcing every source into an inaccurate generic shape.
- Make imports repeatable and safe: detect existing courses, avoid duplicate resources, report changed or unavailable source content, and do not silently overwrite a user's personal progress or notes.

Prefer official APIs, feeds, downloadable metadata or documented public pages where available. Do not assume that a provider permits bulk scraping or automated downloading. Respect access rules, rate limits, robots.txt policies and provider terms.

## 6. Licensing and content handling

This is a foundational requirement, not a later polish task.

- Evaluate each provider's terms before implementing an adapter.
- Determine rights at the resource level whenever the source supplies resource-level notices.
- Preserve attribution, license identifiers, original notices and canonical source URLs.
- Download only materials for which the contemplated copying and local storage are permitted.
- Keep restricted, third-party, permission-only or unclear materials link-only unless the applicable permission clearly allows more.
- Do not assume that a course being publicly accessible means every file can be copied, redistributed or processed by an external AI service.
- Keep the application's PolyForm Noncommercial license separate from every provider's course-content licenses.
- Do not relicense source materials or remove their original notices.

The existing [MIT OCW licensing guide](OCW-LICENSING.md) is a starting point for the rights-handling model, not a substitute for reviewing each additional provider.

## 7. Proposed delivery stages

### Stage A — Research and source evaluation

- Compare candidate providers, beginning with Open Yale Courses.
- Document available course metadata, syllabus structure, resources, assignments and formats.
- Review terms of use, licenses, attribution requirements and automation restrictions.
- Select one additional provider for the first implementation.

**Exit condition:** a documented provider assessment and a realistic first-provider scope.

### Stage B — Unified course catalogue

- Design the cross-provider course and provider data model.
- Add provider identity and source information to course discovery.
- Build a catalogue/search experience that can show courses from more than one provider.
- Provide a course preview before import.

**Exit condition:** users can discover and inspect courses from the existing source and at least one additional supported source.

### Stage C — Complete course structure import

- Import syllabus and course-unit structure.
- Associate resources with the relevant units.
- Import assignments and other assessment metadata where available.
- Preserve source links, attribution and rights metadata.
- Show import completeness and explain missing or link-only content.

**Exit condition:** a supported course can be added as a coherent study workspace, not merely as a flat list of files.

### Stage D — Reliability and user experience

- Support re-import/update checks without overwriting user-created schedules, notes, submissions or progress.
- Add duplicate detection, partial-import recovery and useful import reports.
- Test against saved fixtures as well as live provider pages.
- Verify offline access to previously imported metadata and downloaded eligible resources.

**Exit condition:** imports are repeatable, understandable and safe for existing user data.

### Stage E — Expand provider coverage

- Add providers one at a time using the adapter architecture.
- Require a rights review and representative-course tests for each provider.
- Prioritize sources that provide coherent syllabi, resources and assignments.

**Exit condition:** the catalogue can grow without making the importer fragile or weakening licensing safeguards.

## 8. Non-goals and guardrails

- Do not promise that every course will have a complete syllabus, downloadable resources, assignments, solutions or rubrics.
- Do not scrape entire university websites indiscriminately.
- Do not bypass access controls, paywalls, rate limits or source restrictions.
- Do not download or redistribute material solely because it is publicly viewable.
- Do not let a new provider integration break the existing MIT OCW workflow.
- Do not replace users' personal study schedules, notes, submissions or progress during a course refresh.
- Do not make AI processing automatic; retain the existing explicit configuration and consent model.

## 9. Definition of success

Version 2.0 should make Untitled Uni Tutor feel like a **unified personal library of open university courses**.

A user should be able to find a course from a supported institution, understand what the source actually provides and permits, import its syllabus and available academic structure, choose eligible resources, and study the course through the existing workspace.

The measure of success is the quality and coherence of the imported course experience—not the raw number of providers or courses listed.

---

This document records the intended direction for future development. It is a planning document, not a commitment that every listed feature or provider will be implemented in a particular release.

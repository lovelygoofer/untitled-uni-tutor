# MIT OpenCourseWare licensing and content-handling guide

**Purpose:** operational guidance for importing and using MIT OpenCourseWare (OCW) materials in Untitled Uni Tutor.  
**Last checked:** 2026-12-19  
**Status:** project guidance, not legal advice.

This document describes how the application should identify, preserve and respect the rights information published with OCW resources. It does not grant a license to MIT materials or third-party materials. The application's own source code is separately licensed under the [PolyForm Noncommercial License 1.0.0](../LICENSE.md).

## 1. Two separate licensing layers

Untitled Uni Tutor has its own software license. MIT OCW course materials and other resources have separate content licenses and rights notices.

- **Application source code:** PolyForm Noncommercial License 1.0.0. It allows use, modification and redistribution only for permitted noncommercial purposes under its terms. Commercial use is not permitted without separate written permission. See [LICENSE.md](../LICENSE.md).
- **MIT OCW resources:** generally CC BY-NC-SA 4.0 where the individual resource is covered by the standard OCW license.
- **Third-party resources and dependencies:** remain under their own applicable licenses and notices.

The application's noncommercial software license does not automatically apply to imported materials. Likewise, an OCW content license does not grant rights to the application's source code.

## 2. The important distinction

MIT OCW is openly licensed, but **not every item displayed on an OCW course page is necessarily covered by the OCW Creative Commons license**.

MIT's OCW terms identify the standard license as **Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)**. MIT says the vast majority of OCW materials are covered unless marked otherwise. Some third-party material is included under permission and may carry a required credit line. Other material is marked **"All rights reserved"** and is included for viewing under a fair-use rationale; that material is not covered by the OCW Creative Commons license.

Therefore:

- Never infer that a resource is reusable merely because it appears on an OCW page.
- Never infer a resource's license solely from the course title, URL, or the fact that it is hosted by MIT.
- Preserve the license and attribution information at the **resource level**, not only at the course level.
- If the applicable rights cannot be established, keep the resource as an external link and do not download or redistribute it.

Official sources are linked in [§10](#10-official-sources).

## 3. Standard OCW license: CC BY-NC-SA 4.0

For material actually covered by CC BY-NC-SA 4.0, the license permits copying, redistribution and adaptation, subject to its conditions.

| Element | Practical meaning |
|---|---|
| **BY — Attribution** | Give appropriate credit, identify the source, link to the license, and indicate whether changes were made. Preserve supplied creator, copyright, license and disclaimer notices where applicable. Do not imply MIT or an instructor endorses this application or its output. |
| **NC — NonCommercial** | Do not use the licensed material for purposes primarily intended for or directed toward commercial advantage or monetary compensation. |
| **SA — ShareAlike** | If distributing adapted material, distribute the adaptation under the same license or a compatible license as required by the legal code. |
| **No additional restrictions** | Do not impose legal terms or technological measures that prevent others from exercising rights the license grants. |

The deed is a readable summary; the [full legal code](https://creativecommons.org/licenses/by-nc-sa/4.0/legalcode) controls.

### What this means for this project

Untitled Uni Tutor is intended as a non-commercial, private, local-first study tool. For resources confirmed to be under the standard OCW license, the app may support the non-commercial uses allowed by that license, while preserving attribution and license metadata.

This is not a blanket approval for public hosting, paid access, advertising, commercial deployment, redistribution of course packs, or bundling OCW content into another product. Those uses need separate review and may require permission from the rights holder.

Do not assume that the entire application must be licensed under CC BY-NC-SA merely because it can store or display CC-licensed course materials. Conversely, do not assume that the application's PolyForm license overrides the conditions attached to imported content. Keep software licensing and content licensing separate.

## 4. Resource categories and required handling

The application should use the following conservative operational categories. These are application classifications, not legal conclusions.

| Category | Meaning | Default application behavior |
|---|---|---|
| `open_license` | Resource-level license is identified and permits the contemplated use, such as CC BY-NC-SA 4.0. | May be offered for selective download, subject to configured limits and license conditions. Preserve license and attribution. |
| `provider_permitted` | OCW identifies third-party material as used with permission, with a credit line or other specific conditions. | Preserve the exact credit/permission notice. Download only where the source and applicable permission support the intended use. Do not strip or rewrite the notice. |
| `restricted` | Resource is marked "All rights reserved", or its notice expressly excludes reuse/download. | **Link-only.** Do not download, copy into managed storage, adapt, redistribute, or send to an external AI provider through this importer. |
| `unknown` | License is missing, conflicting, unreadable, or cannot be confidently associated with the individual resource. | **Link-only.** Preserve the source URL and raw metadata; explain why it was not downloaded. No user override in v1. |

### Third-party material with a permission credit

MIT explains that some third-party material is covered by the OCW Creative Commons license and is marked with a credit line such as "Courtesy of [copyright owner]. Used with permission." When such a notice is present:

- retain the complete credit line verbatim;
- retain any separate creator/copyright/license notice;
- do not treat the credit line as optional decoration;
- do not assume that every third-party item has the same permission—inspect the actual item notice.

### "All rights reserved" material

MIT's guidance distinguishes this material from the standard OCW-licensed content. It may be viewable on the OCW page, but that does not automatically grant permission to download, copy, modify, reuse, remix or redistribute it.

The application should keep the source link and a clear restricted status, rather than making a local copy.

## 5. Rights metadata and precedence

The importer must preserve the source's rights information without silently normalizing away the original evidence.

For every discovered resource, retain at least:

- source URL and resource identifier;
- raw resource-level license value and attribution/credit text;
- license URL, when supplied or reliably identified;
- raw course-level license and attribution as separate course metadata;
- where each rights value came from (resource metadata, course fallback, visible page notice, or manual review);
- the application's derived `rights_class` and the reason for that classification;
- retrieval/download decision and timestamp, including a reason when the resource remains link-only.

### Precedence rules

1. A resource-specific rights notice takes precedence over a course-level default.
2. A course-level license may be used as a fallback only when the resource has no contrary resource-specific notice and the source structure supports that fallback.
3. A resource-specific "All rights reserved" or other restriction must never be overridden by a more permissive course-level license.
4. Conflicting or ambiguous notices produce `unknown` or `restricted`, not `open_license`.
5. Keep the original source strings verbatim alongside normalized values. Do not replace the raw evidence with a guessed SPDX identifier or a guessed Creative Commons URL.

## 6. Attribution display

For any locally stored or displayed resource, show attribution in a place a user can find without having to inspect database records.

A useful attribution record should include, where supplied:

- resource title;
- creator or instructor name;
- MIT OpenCourseWare as the source/publisher;
- original resource URL;
- license name and link;
- copyright and permission notices;
- whether the app transformed the resource (for example, extracted text or generated a summary).

Example format (populate from actual source metadata; do not invent missing names):

> "[Resource title]" by [creator, if supplied], from MIT OpenCourseWare, [course title and edition]. Licensed under [actual license and link]. Source: [original URL]. Changes: [describe actual changes, if any]. MIT does not endorse this application.

This is a template, not a substitute for retaining all notices required by the source and license.

## 7. AI features and external services

Content licensing and user privacy consent are separate questions.

The current MIT OCW terms include a section on AI training and state conditions for training on OCW content, including attribution, non-commercial use and ShareAlike requirements for derivative models or AI systems that incorporate the content through training. This statement must **not** be read as blanket permission to use every item visible on OCW: material marked "All rights reserved", externally linked content, and third-party content with separate terms still require their own rights analysis.

For this project:

- Do not use imported OCW materials to train or fine-tune a model as part of the current scope.
- Do not send `restricted` or `unknown` resources to external AI services.
- Do not assume that permission to view or locally store a resource automatically permits external AI processing.
- Keep external AI disabled unless the user configures a provider and explicitly enables the relevant consent.
- A user's consent to transmit their data is not a substitute for copyright permission from the content owner.
- Record provider, data categories and source references for any approved external processing.

Whether a particular AI inference workflow is permitted by a particular resource license can depend on the facts and applicable law. Do not make a blanket legal claim in code or UI.

## 8. External links and linked platforms

A link from an OCW page to YouTube, archive.org, a publisher, a library, a textbook platform or another website does not make that external site's content subject to the OCW license.

- Preserve the external URL and identify it as externally hosted.
- Do not infer the external platform's license from the OCW course license.
- Follow the external provider's own terms and the resource's own rights notices.
- Keep videos link-only by default, consistent with the importer specification.
- Do not scrape or download external content merely because an OCW page links to it.

## 9. Implementation policy for the importer

The importer should apply these rules in order:

1. Discover the resource and retain its source URL and raw metadata.
2. Collect resource-level license and attribution fields, plus any explicit rights notices exposed with the resource.
3. Consult the course-level license only as a documented fallback.
4. Classify the resource as `open_license`, `provider_permitted`, `restricted` or `unknown`.
5. Show the classification, source notice and reason in the resource inventory before the user selects downloads.
6. Permit selective downloads only for categories approved by the rights policy.
7. Keep restricted/unknown resources link-only, with no user override in v1.
8. Preserve the original file bytes, source URL, license evidence and attribution after download.
9. Include skipped/link-only counts and reasons in the import report.
10. If source rights metadata changes on refresh, flag the resource for review. Do not silently continue using a previously permissive classification when the new source indicates a restriction.

Do not treat HTTP status, file extension, MIME type, or successful access to a file URL as evidence of permission to copy it.

## 10. Scope and limitations

This document is an engineering policy based on the official sources below. It is not legal advice and does not resolve every jurisdiction-specific question, fair-use/fair-dealing issue, privacy/publicity right, trademark issue, or license compatibility question.

When the source is unclear, the safe product behavior is to preserve a link and ask for review rather than copy the material. For public redistribution, commercial use, or a disputed resource, obtain qualified legal guidance or permission from the relevant rights holder.

This guide concerns **MIT OCW content**. It does not change the license for Untitled Uni Tutor's source code, which is covered separately by the [PolyForm Noncommercial License 1.0.0](../LICENSE.md).

## 11. Official sources

Checked 2026-12-19:

1. [MIT OpenCourseWare — Privacy and Terms of Use](https://ocw.mit.edu/pages/privacy-and-terms-of-use/) — current OCW terms, CC BY-NC-SA 4.0 and AI-training section.
2. [MIT OpenCourseWare — Get Started](https://ocw.mit.edu/pages/get-started/) — general reuse guidance and explanation that course packs/readings may contain proprietary copyrighted works not provided under the OCW license.
3. [MIT Learn — How is "all rights reserved" content different from the rest of MIT OCW's content?](https://support.learn.mit.edu/hc/en-us/articles/42907355551259-How-is-all-rights-reserved-content-different-from-the-rest-of-MIT-OCW-s-content) — distinction between CC-licensed materials, permission credit lines and all-rights-reserved items.
4. [MIT Learn — What are the requirements of use for MIT OpenCourseWare?](https://support.learn.mit.edu/hc/en-us/articles/42909882604315-What-are-the-requirements-of-use-for-MIT-OpenCourseWare) — attribution, non-commercial and ShareAlike requirements.
5. [Creative Commons — CC BY-NC-SA 4.0 deed](https://creativecommons.org/licenses/by-nc-sa/4.0/deed.en) and [full legal code](https://creativecommons.org/licenses/by-nc-sa/4.0/legalcode) — license summary and controlling legal text.
6. [PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0) — license for the application's original source code.

Re-check the live terms and each resource's notices when implementing or using the importer; this document is a snapshot of the sources checked on the date above.

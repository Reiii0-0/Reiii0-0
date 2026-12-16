# Animated GitHub profile card plan

## Goal and visual direction

Keep the existing Activity archive, its commit and rolling contribution totals, and its monthly contribution chart. Add an animated language breakdown below it. Keep the short bio and `I use Arch btw.` line.

The language chart groups public, non-fork repositories owned by Rei. Each row shows an exact code line count and its share of counted lines. It shows up to five named programming languages and groups any remaining programming languages as `Other`. A short README line lists the tech stack found in Rei's portfolio projects and repositories.

## Data and research

`scripts/update_stats.py` fetches the contribution snapshot and paginates the owned public repository inventory through GitHub GraphQL. Date boundaries use UTC so local runs and GitHub Actions query the same window. Each non-empty repository is represented by its ID, default branch, commit, and tree. `scripts/language_loc.py` shallow-fetches the observed commit and verifies its tree before scanning. The checkout preserves symlinks and disables automatic line ending conversion. The scan skips symlinks.

Tokei 15.0.0 counts lines classified as code in tracked source files. It runs with empty configuration directories so local settings cannot change cached results. The language policy includes SQL and Shell, merges TSX into TypeScript and JSX into JavaScript, and excludes markup, documentation, and configuration formats. Python notebook code cells are extracted before counting, with support for both string and array sources. Non-Python and unknown kernels are skipped and logged. Notebook Markdown, outputs, and metadata are excluded. A `.cls` file is excluded from VB6/VBA when it identifies itself as a LaTeX class. Rounded shares use largest remainders so they total exactly 100.0 percent when the distribution contains code.

SVG images can animate with embedded CSS, but scripts and external assets are restricted. The CSS bars therefore include a static final state and a `prefers-reduced-motion` path. [MDN SVG image limits](https://developer.mozilla.org/en-US/docs/Web/SVG/Guides/SVG_as_an_image) · [MDN reduced motion](https://developer.mozilla.org/en-US/docs/Web/CSS/@media/prefers-reduced-motion)

## Layout and motion

Place language rows below the preserved contribution archive. Keep the card at 720 units wide and use the existing cream, ink, blue, and rust palette. Percent bars use a full 100 percent track. The leading named language uses rust, and other languages use blue. Give rows enough space for 32-unit labels and 30-unit count and share values in a 308-pixel mobile column.

The existing contribution bars keep their 640 ms rise animation. Language bars fill left to right after that sequence, with a 240 ms ease-out and a 48 ms stagger. Labels and percentages stay still. Reduced motion and browsers without CSS animation show the complete chart.

## Update and verification

GitHub Actions schedules a refresh every five minutes and supports manual runs. It caches the pinned Tokei binary and saves code line counts by repository ID and tree. Each refresh scans new or changed trees and removes repositories outside the current inventory. The code line cache refreshes after all scans succeed. Scanning errors leave the previous published card in place. The alternative text describes the monthly contribution chart, repository scope, and each displayed language count and share.

Before publishing, check that the language shares sum to 100 percent after rounding, that the original contribution chart remains, and that the language bars animate in the embedded SVG on desktop and a 308-pixel mobile column. Check that reduced motion shows the full static chart. After publishing, inspect the live profile and wait for the Actions updater to succeed.

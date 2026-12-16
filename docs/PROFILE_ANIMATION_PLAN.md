# Animated GitHub profile card plan

## Goal and visual direction

Keep the existing Activity archive, its commit and rolling contribution totals, and its monthly contribution chart. Add an animated language breakdown below it. Keep the short bio and `I use Arch btw.` line.

The language chart groups public, non-fork repositories owned by Rei. It shows the top five languages by total code size and combines the rest as `Other`. A short README line lists the tech stack found in Rei's portfolio projects and repositories.

## Data and research

`scripts/update_stats.py` fetches the contribution snapshot and owned public repositories through GitHub GraphQL. Date boundaries use UTC so local runs and GitHub Actions query the same window. It sums `LanguageEdge.size` for each language, then calculates the language shares from the combined byte total. Both repository and per-repository language connections paginate. Rounded shares use largest remainders so the displayed values total exactly 100.0 percent.

GitHub defines `LanguageEdge.size` as code bytes and `LanguageConnection` as the repository language breakdown. [GitHub GraphQL repository reference](https://docs.github.com/en/graphql/reference/repos)

SVG images can animate with embedded CSS, but scripts and external assets are restricted. The CSS bars therefore include a static final state and a `prefers-reduced-motion` path. [MDN SVG image limits](https://developer.mozilla.org/en-US/docs/Web/SVG/Guides/SVG_as_an_image) · [MDN reduced motion](https://developer.mozilla.org/en-US/docs/Web/CSS/@media/prefers-reduced-motion)

## Layout and motion

Place language rows below the preserved contribution archive. Keep the card at 720 units wide and use the existing cream, ink, blue, and rust palette. Percent bars use a full 100 percent track. The leading named language uses rust, and other languages use blue. Give rows enough vertical space for 32-unit labels and 30-unit percentages in a 308-pixel mobile column.

The existing contribution bars keep their 640 ms rise animation. Language bars fill left to right after that sequence, with a 240 ms ease-out and a 48 ms stagger. Labels and percentages stay still. Reduced motion and browsers without CSS animation show the complete chart.

## Update and verification

The existing GitHub Actions workflow refreshes the README and SVG every five minutes. The card links to Rei's public repositories. Its alternative text describes the monthly contribution chart, repository scope, and each displayed language share.

Before publishing, check that the language shares sum to 100 percent after rounding, that the original contribution chart remains, and that the language bars animate in the embedded SVG on desktop and a 308-pixel mobile column. Check that reduced motion shows the full static chart. After publishing, inspect the live profile and wait for the Actions updater to succeed.

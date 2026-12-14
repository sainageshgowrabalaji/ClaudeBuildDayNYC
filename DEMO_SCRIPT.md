# NYC Business Launchpad: 2-minute demo script

_Claude Build Day NYC · Dec 12, 2026_

About 270 spoken words, which leaves time for clicks inside 2:00. Everything is shown live, and the labels match the team's latest UI (upstream main, "Collapsible copilot"). Stage directions are in italics. Everything else is spoken.

| Beat | Time | What it does |
| --- | --- | --- |
| Problem | 0:00 to 0:35 | Record business starts, high early failure, and what a founder has to figure out: structure, location, EIN, needs that differ by business type |
| Goal and Tavily | 0:35 to 0:50 | Describe your business, get a cited step-by-step launch plan, built from live official sources |
| Walkthrough | 0:50 to 1:45 | Food truck in Astoria: Live pipeline, Launch checklist, "Walk me through it", citations and progress, map, Copilot |
| Local impact | 1:45 to 2:00 | Who it helps and why it matters for neighborhoods |

**Setup:** open the app at `localhost:8000` (add `?demo=1` if you're using demo mode) before you start, zoom the browser to about 110%, and run the food truck query once, including "Walk me through it", the map and one Copilot question, so you know the timing. Note which step the plan actually labels as the commissary step. If your demo data uses a different business, swap it in; the food truck versus boutique contrast still works as a spoken line.

## The script

### 1. The problem (0:00 to 0:35)

*On screen: title slide or the Launchpad homepage.*

"Last year Americans filed about **5.7 million** applications to start a business, a record. Here in New York City, roughly **31,000** small businesses open every year. But about **one in five** closes within its first year, and **more than half** are gone within five.

Getting off the ground is a maze. **LLC or sole proprietor?** **Where** can you open? When do you need an **EIN**? And it depends on what you're building. A **food truck** needs a vending license, a permit from a waitlist and a commissary. A **boutique** needs a storefront zoned for retail and a sales tax certificate."

### 2. The goal and how Tavily solves it (0:35 to 0:50)

*On screen: the homepage, scrolled to the "How it works" cards.*

"NYC Business Launchpad takes you from idea to open doors. You **describe your business**, and you get a **step-by-step launch plan** built for it. **Tavily** reads live nyc.gov and ny.gov pages, and **Claude** turns them into ordered steps, each linked to its source."

### 3. How it works: a food truck in Astoria (0:50 to 1:45)

*Tap the "food truck" chip and the "Queens" chip, add "Astoria" to the box, and click "Build my plan →".*

"I describe my business: a food truck in Astoria, Queens."

*The progress steps run: "Searching official sources", "Reading agency pages", "Writing your plan". Point at the "Live pipeline" card.*

"The live pipeline shows every Tavily search and page read as it happens."

*The plan loads. Point at the stat chips, then the "Launch checklist".*

"Back comes my launch checklist, in order: business structure, EIN, sales tax, then the vending license, permit and commissary, with agencies, fees and a timeline."

*Click "Walk me through it" on the commissary step (or any step the plan shows).*

"Not sure about a step? **Walk me through it** covers what to do before I start, how to do it, mistakes to avoid, and text that's ready to paste."

*Click a superscript citation so the official page opens. Come back and tick one checkbox; "Your progress" updates.*

"Every step cites a **live, official source**, and I can check steps off as I go."

*Scroll to the "Local market & customer map" and click a spot to open "Find space to rent near here".*

"The **map** shows competitors in red, where my customers are in green, and space to rent nearby."

*Click "Ask Copilot" and tap "What should I do first this week?"*

"And when questions come up, the **Copilot** answers with fresh sources."

### 4. Local impact (1:45 to 2:00)

*On screen: back to "Your progress" and the checklist, or a closing slide.*

"For the tens of thousands of New Yorkers starting out each year, especially first-time and immigrant owners, that's the difference between guessing and getting open. Launchpad helps more neighborhood businesses make it past year one."

## Stats and sources

| Script line | Figure | Source |
| --- | --- | --- |
| "5.7 million applications" | About 5.7 million US business applications in 2025, the highest full year since the series began in 2004 | [Census Bureau, Business Formation Statistics](https://www.census.gov/econ/bfs/index.html) (annual total summed from monthly data, as reported by [Founder Reports](https://founderreports.com?p=3534)) |
| (backup) | 976,437 new private-sector establishments opened in the year to March 2025 | [BLS Business Employment Dynamics, Table 7](https://www.bls.gov/bdm/us_age_naics_00_table7.txt) |
| "one in five closes in year one" | 78.9% of establishments opened in the year to March 2025 were still open a year later | [BLS BED, Table 7](https://www.bls.gov/bdm/us_age_naics_00_table7.txt) |
| "more than half gone within five" | 47.2% of the March 2021 cohort survived to March 2026; 34.2% of the 2016 cohort survived ten years | [BLS BED, Table 7](https://www.bls.gov/bdm/us_age_naics_00_table7.txt) |
| "roughly 31,000 open every year" | 62,000 NYC small businesses started from Q4 2021 to Q3 2023 (eight quarters), one in three of all NYC small businesses; record 183,000 total | [NYCEDC press release, May 2024](https://edc.nyc/press-release/nycedc-announces-record-breaking-number-small-businesses-new-report) |
| "6,000 rules" | Over 6,000 rules and regulations and about 250 business licenses and permits; a restaurant may deal with up to eight City agencies before opening | [NYC SBS, Small Business First report](https://www.nyc.gov/assets/sbs/downloads/pdf/about/reports/small-business-first-report.pdf) |
| "supervisory vending license, a unit permit from a waitlist, and a commissary" | A full-term mobile food vending unit permit requires a supervisory license and being called from the waiting list; trucks must be stored and cleaned daily at a permitted commissary | [NYC Business, Mobile Food Vending Unit Permit](https://nyc-business.nyc.gov/nycbusiness/description/mobile-food-vending-unit-permit-full-term); [NYC Health, Mobile Food Vendors](https://www.nyc.gov/site/doh/business/food-operators/mobile-and-temporary-food-vendors.page) |
| (backup) | 56 steps to start a barbershop in New York, 12 in person; government costs to open a restaurant start at $2,882 | [Institute for Justice, Barriers to Business](https://ij.org/press-release/new-report-shows-how-new-york%E2%80%AFburdens-small-businesses%E2%80%AFwith%E2%80%AFcostly-and-time-consuming-rules-and-regulations%E2%80%AF%E2%80%AF-%E2%80%AF) |

**Caveats if a judge asks:** Census counts applications for an employer ID, and many never become active businesses. BLS counts establishments, not firms. The NYCEDC figure is a two-year total, so 31,000 a year is an average. The Small Business First report dates from 2015, so the rule count is a floor. The 5.7 million annual total comes from two analyses of Census monthly data that agree on about 5.7 million.

## Delivery tips and backup lines

- Pause for a beat after "more than half are gone within five," then land the food truck versus boutique contrast slowly. Those two lines set up everything else.
- Say "Tavily" clearly in beat 3 and again in beat 4; it is a Tavily-sponsored day.
- While results load, keep talking. If they take more than a few seconds, point at the Live pipeline and use: "Tavily is reading official NYC and State pages for this exact business type, so a food truck and a boutique get different answers."
- If the demo stalls, use: "Here's one I ran earlier," and switch to a screenshot or a second tab with results already loaded.
- If you run long, cut the live pipeline line and just point at the card.
- Read it aloud once with a timer. At 150 words per minute it lands right at 2:00; most people speed up on stage, which gives you a little slack.

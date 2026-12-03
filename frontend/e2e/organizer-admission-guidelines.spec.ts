import {test,expect} from "@playwright/test";

for(const locale of ["en","cs"] as const){
  test("organizer application shows positive focus and public criteria in "+locale,async({page})=>{
    const cs=locale==="cs";
    await page.goto("/organizer/apply?lang="+locale);
    const scope=page.locator('section[aria-labelledby="organizer-scope"]');
    await expect(scope.getByRole("heading",{name:cs?"Zaměření platformy":"Our focus"})).toBeVisible();
    await expect(scope).toContainText(cs?"Každou žádost posuzujeme individuálně":"We review each application individually");
    await expect(scope).not.toContainText(/koncerty|concerts/i);
    const link=scope.getByRole("link",{name:cs?"Pravidla pro pořadatele":"Organizer guidelines"});
    await expect(link).toHaveAttribute("href","/organizer/rules#"+locale);
    await link.click();
    await expect(page).toHaveURL(/\/organizer\/rules#(?:en|cs)$/);
    const rules=page.locator("article#"+locale);
    await expect(rules).toContainText(cs?"koncerty":"concerts");
    await expect(rules).toContainText(cs?"přezkum":"reconsideration");
    await expect(rules.getByRole("link",{name:cs?"Zpět k žádosti":"Back to application"})).toBeVisible();
  });
}

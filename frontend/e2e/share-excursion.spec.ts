import { expect, test } from "@playwright/test";

const excursion = {
  id: 67,
  title: "Прогулка вокруг Шарташа",
  status: "published",
  agency: { id: 5, name: "Альбина", contacts: {} },
  description: "Прогулка у озера",
  price_rub: 1500,
  duration_hours: 2,
  has_meal: false,
  places: [],
  dates: [],
  photos: [],
  rating: { value: null, reviews_count: 0 },
  reviews: { demo: false, items: [] },
};

test.beforeEach(async ({ page }) => {
  await page.route("**/api/v1/**", async (route) => {
    if (new URL(route.request().url()).pathname === "/api/v1/excursions/67") {
      await route.fulfill({ status: 200, json: excursion });
    } else {
      await route.fulfill({ status: 200, json: {} });
    }
  });
});

test("Э-2: копирует прямую ссылку на экскурсию и показывает подтверждение", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/excursions/67?sort=rating");
  await page.getByRole("button", { name: "Скопировать ссылку" }).click();

  await expect(page.getByRole("status")).toHaveText("Ссылка скопирована");
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied).toBe(new URL("/excursions/67", page.url()).href);
  await page.goto(copied);
  await expect(page.getByRole("heading", { name: excursion.title })).toBeVisible();
});

test("Э-2: показывает ошибку, если браузер запретил копирование", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: async () => { throw new Error("blocked"); } },
    });
  });
  await page.goto("/excursions/67");
  await page.getByRole("button", { name: "Скопировать ссылку" }).click();

  await expect(page.getByRole("alert")).toHaveText("Не удалось скопировать ссылку");
  await expect(page.getByRole("heading", { name: excursion.title })).toBeVisible();
});

test("Э-2: кнопкой можно воспользоваться с клавиатуры", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/excursions/67");
  await page.getByRole("button", { name: "Скопировать ссылку" }).focus();
  await page.keyboard.press("Enter");

  await expect(page.getByRole("status")).toHaveText("Ссылка скопирована");
});


test("Э-2: кнопка доступна на разных экранах, сравнение осталось", async ({ page }) => {
  await page.goto("/excursions/67");
  await expect(page.getByRole("button", { name: "Скопировать ссылку" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Добавить к сравнению" })).toBeVisible();
  for (const width of [320, 390, 1440]) {
    await page.setViewportSize({ width, height: 844 });
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
    );
    expect(overflow).toBe(false);
  }
});

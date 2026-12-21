import assert from "node:assert/strict";
import { test } from "node:test";

import { copyExcursionLink } from "../src/shared/copyExcursionLink.ts";

test("копирует прямую ссылку на нужную экскурсию", async () => {
  const copied = [];
  const clipboard = { writeText: async (text) => { copied.push(text); } };

  await copyExcursionLink(67, "http://127.0.0.1:5173", clipboard);

  assert.deepEqual(copied, ["http://127.0.0.1:5173/excursions/67"]);
});

test("использует текущий origin и не добавляет параметры поиска", async () => {
  let copied = "";
  const clipboard = { writeText: async (text) => { copied = text; } };

  await copyExcursionLink(12, "https://tropa.example", clipboard);

  assert.equal(copied, "https://tropa.example/excursions/12");
});

test("передаёт ошибку записи в буфер обмена вызывающему коду", async () => {
  const clipboard = { writeText: async () => { throw new Error("Доступ запрещён"); } };

  await assert.rejects(copyExcursionLink(67, "https://tropa.example", clipboard), /Доступ запрещён/);
});

test("возвращает понятную ошибку, если Clipboard API недоступен", async () => {
  await assert.rejects(copyExcursionLink(67, "https://tropa.example", undefined), /Буфер обмена недоступен/);
});

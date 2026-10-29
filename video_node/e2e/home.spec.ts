import { expect, test } from "@playwright/test";

test("トップ画面を開くと、アプリ名の見出しとバックエンドに接続できたことが見える", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByRole("heading", { level: 1 })).toHaveText("動画AI解析ノードアプリ");
  await expect(page.getByRole("status")).toHaveText("バックエンド: 接続OK");
});

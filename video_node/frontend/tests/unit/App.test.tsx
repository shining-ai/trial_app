import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "../../src/App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("アプリ名の見出しと、稼働確認APIが ok を返したときの接続OKの表示が出る", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ status: "ok" }), { status: 200 })),
  );

  render(<App />);

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("動画AI解析ノードアプリ");
  expect((await screen.findByText("バックエンド: 接続OK")).getAttribute("role")).toBe("status");
});

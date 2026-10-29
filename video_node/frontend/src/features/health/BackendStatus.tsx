import { useEffect, useState } from "react";
import { getJson } from "../../shared/httpClient";

type Status = "checking" | "ok" | "error";

const LABELS: Record<Status, string> = {
  checking: "バックエンド: 確認中",
  ok: "バックエンド: 接続OK",
  error: "バックエンド: 接続できません",
};

/** バックエンドの稼働確認APIを呼び、接続できるかを表示する。 */
export function BackendStatus() {
  const [status, setStatus] = useState<Status>("checking");

  useEffect(() => {
    getJson<{ status: string }>("/api/health")
      .then((body) => setStatus(body.status === "ok" ? "ok" : "error"))
      .catch(() => setStatus("error"));
  }, []);

  return <p role="status">{LABELS[status]}</p>;
}

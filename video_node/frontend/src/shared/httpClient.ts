/** バックエンドのAPIからJSONを取得する。成功以外の応答は例外にする。 */
export async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(path);
  if (!response.ok) {
    throw new Error(`GET ${path} が ${response.status} で失敗しました`);
  }
  return (await response.json()) as T;
}

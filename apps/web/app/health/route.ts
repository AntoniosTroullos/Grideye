// Liveness check for Docker. It needs no database.
export function GET() {
  return Response.json({ status: "ok" });
}

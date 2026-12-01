import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { Shell } from "@/components/shell";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  if (!(await cookies()).get("grideye_session")) redirect("/login");
  return <Shell>{children}</Shell>;
}

import { redirect } from "next/navigation";

// The old setup wizard saved nothing. Settings edits the real config, so old links land there.
export default function SetupPage() {
  redirect("/settings");
}

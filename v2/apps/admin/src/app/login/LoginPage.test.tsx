import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import LoginPage from "./page";

const replace = vi.fn();
const login = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }) }));
vi.mock("@/lib/api/client", () => ({ apiClient: { login: (...a: unknown[]) => login(...a) } }));

const wrap = () => render(<QueryClientProvider client={new QueryClient()}><LoginPage /></QueryClientProvider>);

function fill(email: string, password: string) {
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: email } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("LoginPage", () => {
  it("shows the server's reason when sign-in fails", async () => {
    login.mockRejectedValue({ detail: "Wrong email or password" });
    wrap();
    fill("a@example.com", "nope");
    expect(await screen.findByRole("alert")).toHaveTextContent("Wrong email or password");
  });

  it("sends someone with a temporary password to change it", async () => {
    login.mockResolvedValue({ must_change: true });
    wrap();
    fill("a@example.com", "temporary-pass");
    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/account"));
  });
});

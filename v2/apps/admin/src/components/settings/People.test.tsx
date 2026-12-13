import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { People } from "./People";

const addPerson = vi.fn();
vi.mock("@/lib/api/client", () => ({ apiClient: { addPerson: (...a: unknown[]) => addPerson(...a), resetPerson: vi.fn() } }));
let peopleError: Error | null = null;
vi.mock("@/lib/api/hooks", () => ({
  useAuthStatus: () => ({ data: { mode: "password", signed_in: true } }),
  usePeople: () => ({
    data: [{ id: "1", email: "ada@example.com", name: "Ada", role: "admin", can_sign_in: true, locked: false, last_login_at: null }],
    error: peopleError,
  }),
}));

const wrap = () => render(<QueryClientProvider client={new QueryClient()}><People /></QueryClientProvider>);

describe("People", () => {
  it("adds a person and shows the temporary password once", async () => {
    addPerson.mockResolvedValue({ id: "2", email: "vic@example.com", name: "Vic", role: "viewer", temporary_password: "tmp-pass-123456" });
    wrap();
    expect(screen.getByText("Ada")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "vic@example.com" } });
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Vic" } });
    fireEvent.click(screen.getByRole("button", { name: "Add person" }));
    expect(await screen.findByText("tmp-pass-123456")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "I have handed it over" }));
    expect(screen.queryByText("tmp-pass-123456")).not.toBeInTheDocument();
  });

  it("hides itself from someone who is not an admin", () => {
    peopleError = new Error("A viewer cannot do this");
    const { container } = wrap();
    expect(container).toBeEmptyDOMElement();
    peopleError = null;
  });
});

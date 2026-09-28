import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth";
import { LoginPage } from "./LoginPage";

function renderLogin() { return render(<MemoryRouter><AuthProvider><LoginPage /></AuthProvider></MemoryRouter>); }
describe("LoginPage", () => {
  beforeEach(() => { vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ access_token: "jwt-token", token_type: "bearer", expires_in: 3600 }), { status: 200 }))); });
  it("submits credentials to the JWT endpoint and stores the token", async () => {
    const user = userEvent.setup(); renderLogin();
    await user.clear(screen.getByLabelText("Email")); await user.type(screen.getByLabelText("Email"), "analyst@example.test");
    await user.clear(screen.getByLabelText("Password")); await user.type(screen.getByLabelText("Password"), "secret");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(fetch).toHaveBeenCalledWith("/api/v1/auth/token", expect.objectContaining({ method: "POST" }));
    expect(localStorage.getItem("fieldproof.access_token")).toBe("jwt-token");
  });
});

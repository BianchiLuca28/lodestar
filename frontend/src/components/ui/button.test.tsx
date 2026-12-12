import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { Button } from "./button";

it("is a button that fires its action", async () => {
  const onClick = vi.fn();
  render(<Button onClick={onClick}>Salva</Button>);
  await userEvent.click(screen.getByRole("button", { name: "Salva" }));
  expect(onClick).toHaveBeenCalledOnce();
});

it("defaults to type=button, so it never submits a form by accident", () => {
  render(<Button>Annulla</Button>);
  expect(screen.getByRole("button")).toHaveAttribute("type", "button");
});

it("does not fire while disabled", async () => {
  const onClick = vi.fn();
  render(
    <Button disabled onClick={onClick}>
      Salva
    </Button>,
  );
  await userEvent.click(screen.getByRole("button"));
  expect(onClick).not.toHaveBeenCalled();
});

it.each(["primary", "secondary", "ghost", "danger"] as const)("has the %s variant", (variant) => {
  render(<Button variant={variant}>x</Button>);
  expect(screen.getByRole("button")).toHaveAttribute("data-variant", variant);
});

it("can render a link that looks like a button", () => {
  render(
    <Button asChild>
      <a href="/piano">Vai al piano</a>
    </Button>,
  );
  expect(screen.getByRole("link", { name: "Vai al piano" })).toHaveAttribute("href", "/piano");
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});

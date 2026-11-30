import {
  formatCouponDates,
  formatDate,
  fractionToPercent,
  formatMoney,
  formatMonth,
  formatPercent,
  formatPrice,
  formatSignedMoney,
  parseAmount,
  parseCouponDates,
  parseDecimal,
  parseNominal,
  percentToFraction,
  todayRome,
} from "./format";

describe("formatSignedMoney", () => {
  const plain = (s: string) => s.replace(/\s/g, " ");
  it("signs expenses with a minus", () => {
    expect(plain(formatSignedMoney("12.5", "expense"))).toBe("−12,50 €");
  });
  it("signs incomes with a plus", () => {
    expect(plain(formatSignedMoney("2150", "income"))).toBe("+2.150,00 €");
  });
  it("leaves transfers unsigned", () => {
    expect(plain(formatSignedMoney("80", "transfer"))).toBe("80,00 €");
  });
});

describe("formatMoney", () => {
  it("formats euros the Italian way", () => {
    expect(formatMoney("1234.56").replace(/\s/g, " ")).toBe("1.234,56 €");
  });

  it("keeps two decimals", () => {
    expect(formatMoney("7").replace(/\s/g, " ")).toBe("7,00 €");
  });
});

describe("formatDate", () => {
  it("formats an ISO date as dd/MM/yyyy", () => {
    expect(formatDate("2026-11-01")).toBe("01/11/2026");
  });
});

describe("parseAmount", () => {
  it.each([
    ["12,50", "12.50"],
    ["12,5", "12.50"],
    ["12.5", "12.50"],
    ["7", "7.00"],
    ["1.234,56", "1234.56"],
    [" 3,20 ", "3.20"],
  ])("reads %s as %s", (input, expected) => {
    expect(parseAmount(input)).toBe(expected);
  });

  it.each(["", "abc", "1,234", "12,345", "-5", "1.2.3"])("rejects %s", (input) => {
    expect(parseAmount(input)).toBeNull();
  });
});

describe("todayRome", () => {
  it("uses the Rome calendar day, not UTC", () => {
    // 23:30 UTC on 31 Oct is already 1 Nov in Rome (UTC+1 in winter).
    expect(todayRome(new Date("2026-10-31T23:30:00Z"))).toBe("2026-11-01");
  });
});

describe("formatPercent", () => {
  it("formats a fraction as an Italian percentage with one decimal", () => {
    expect(formatPercent("0.7200").replace(/\s/g, " ")).toBe("72,0%");
    expect(formatPercent("0.4815").replace(/\s/g, " ")).toBe("48,2%");
    expect(formatPercent("-0.1").replace(/\s/g, " ")).toBe("-10,0%");
  });
});

describe("formatMonth", () => {
  it("names the month in Italian", () => {
    expect(formatMonth("2026-03")).toBe("marzo 2026");
    expect(formatMonth("2025-12")).toBe("dicembre 2025");
  });
});

describe("percent and fraction strings", () => {
  it("turns a typed percentage into an exact API fraction", () => {
    expect(percentToFraction("2,5")).toBe("0.025");
    expect(percentToFraction("3.25")).toBe("0.0325");
    expect(percentToFraction("12")).toBe("0.12");
    expect(percentToFraction(" 0,125 ")).toBe("0.00125");
    expect(percentToFraction("abc")).toBeNull();
    expect(percentToFraction("")).toBeNull();
  });

  it("shows an API fraction as an Italian percentage for the input", () => {
    expect(fractionToPercent("0.025")).toBe("2,5");
    expect(fractionToPercent("0.0325")).toBe("3,25");
    expect(fractionToPercent("0.12")).toBe("12");
    expect(fractionToPercent("0.00125")).toBe("0,125");
  });
});

describe("coupon dates", () => {
  it("reads day/month pairs typed the Italian way", () => {
    expect(parseCouponDates("15/05, 15/11")).toEqual(["05-15", "11-15"]);
    expect(parseCouponDates("1/2")).toEqual(["02-01"]);
    expect(parseCouponDates("")).toEqual([]);
    expect(parseCouponDates("15-05")).toBeNull();
    expect(parseCouponDates("15/05, maggio")).toBeNull();
  });

  it("shows API month-day pairs as day/month", () => {
    expect(formatCouponDates(["05-15", "11-15"])).toBe("15/05, 15/11");
    expect(formatCouponDates([])).toBe("");
  });
});


describe("parseDecimal", () => {
  it("reads Italian or dotted input up to the given decimals", () => {
    expect(parseDecimal("98,4512", 4)).toBe("98.4512");
    expect(parseDecimal("98,70", 4)).toBe("98.7");
    expect(parseDecimal("1.234,5", 4)).toBe("1234.5");
    expect(parseDecimal("142", 4)).toBe("142");
    expect(parseDecimal("12,345678", 4)).toBeNull();
    expect(parseDecimal("0", 4)).toBeNull();
    expect(parseDecimal("abc", 4)).toBeNull();
  });
});

describe("formatPrice", () => {
  it("shows ETF prices in euros and bond prices as a plain % of nominal", () => {
    const plain = (s: string) => s.replace(/\s/g, " ");
    expect(plain(formatPrice("142.35", "equity_etf"))).toBe("142,35 €");
    expect(plain(formatPrice("150.1234", "money_market_etf"))).toBe("150,1234 €");
    expect(formatPrice("98.4512", "govt_bond")).toBe("98,4512");
    expect(formatPrice("98.7", "govt_bond")).toBe("98,70");
  });
});

describe("parseNominal", () => {
  it.each([
    ["10.000", "10000"],
    ["1.500,50", "1500.50"],
    ["10000", "10000"],
    ["2500,5", "2500.5"],
    ["2.5", "2.5"],
  ])("reads %s as %s", (input, value) => {
    expect(parseNominal(input)).toBe(value);
  });

  it.each(["abc", "", "-1", "10.00.0"])("refuses %s", (input) => {
    expect(parseNominal(input)).toBeNull();
  });
});

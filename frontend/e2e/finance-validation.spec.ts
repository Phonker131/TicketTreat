import {test,expect} from "@playwright/test";
import {financeProfileInputError,validCzechIco} from "../lib/finance-validation";

test("Czech IČO validates its checksum, not just eight digits",()=>{
  expect(validCzechIco("00177041")).toBe(true);
  expect(validCzechIco("12345679")).toBe(true);
  expect(validCzechIco("12345678")).toBe(false);
  expect(validCzechIco("00000000")).toBe(false);
  expect(validCzechIco("1234567")).toBe(false);
  expect(validCzechIco("1234567x")).toBe(false);
});

test("billing form reports the correct field before an API request",()=>{
  expect(financeProfileInputError(" ","00177041","")).toBe("name");
  expect(financeProfileInputError("QA Seller","12345678","")).toBe("ico");
  expect(financeProfileInputError("QA Seller","00177041","CZ 123")).toBe("dic");
  expect(financeProfileInputError("QA Seller","00177041","cz12345678")).toBe(null);
  expect(financeProfileInputError("QA Seller","00177041","")).toBe(null);
});

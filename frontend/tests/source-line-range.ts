import { splitLines, sliceLines, validatedLineRange } from "../src/lib/source"
const same = (actual: unknown, expected: unknown) => { if (JSON.stringify(actual) !== JSON.stringify(expected)) throw Error(`expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`) }
same(splitLines("one\r\ntwo\r\n"), ["one", "two"])
same(sliceLines("one\r\ntwo\r\n", 2, 2), "two")
same(validatedLineRange("1", "2", 2), [1, 2])
same(validatedLineRange("2", "2", 2), [2, 2])
for (const [a, b, count] of [["0", "1", 2], ["2", "1", 2], ["1", "3", 2], ["", "1", 2], ["1.5", "2", 2], ["-1", "1", 2], ["99999999999999999999", "99999999999999999999", 2], ["1", "1", 0]]) same(validatedLineRange(a, b, count), null)
console.log("source line range: 12 executable cases passed")
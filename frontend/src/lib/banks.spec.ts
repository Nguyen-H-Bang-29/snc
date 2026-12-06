import { describe, expect, it } from 'vitest';
import { fold, searchBanks } from './banks';

const bank = (code: string, short_name: string, name: string, bin: string) => ({
	code,
	short_name,
	name,
	bin
});
const banks = [
	bank('TCB', 'Techcombank', 'Ngân hàng TMCP Kỹ thương Việt Nam', '970407'),
	bank('VCB', 'Vietcombank', 'Ngân hàng TMCP Ngoại Thương Việt Nam', '970436'),
	bank('DAB', 'DongABank', 'Ngân hàng TMCP Đông Á', '970406'),
	bank('MB', 'MBBank', 'Ngân hàng TMCP Quân đội', '970422')
];

describe('searchBanks', () => {
	it('folds case and diacritics', () => {
		expect(fold(' Đông Á ')).toBe('dong a');
	});
	it('ranks code/short-name prefixes before name matches', () => {
		expect(searchBanks(banks, 'vcb').map((b) => b.code)).toEqual(['VCB']);
		expect(searchBanks(banks, 'viet').map((b) => b.code)).toEqual(['VCB', 'TCB']);
		expect(searchBanks(banks, 'đông á').map((b) => b.code)).toEqual(['DAB']);
		expect(searchBanks(banks, '970422').map((b) => b.code)).toEqual(['MB']);
	});
	it('lists the start of the snapshot for an empty query', () => {
		expect(searchBanks(banks, '', 2)).toHaveLength(2);
	});
});

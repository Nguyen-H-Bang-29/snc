import { ApiError } from './client.js';

/** Vietnamese, user-facing text for an API failure (SPEC: UI copy in Vietnamese). */
export function errorMessage(e: unknown): string {
	if (!(e instanceof ApiError)) return 'Không kết nối được. Kiểm tra mạng rồi thử lại.';
	const wait =
		e.retryAfter === null ? '' : ` sau ${Math.max(1, Math.ceil(e.retryAfter / 60))} phút`;
	switch (e.code) {
		case 'unauthenticated':
			return 'Phiên đăng nhập đã hết. Đang chuyển đến trang đăng nhập…';
		case 'otp_invalid':
			return 'Mã không đúng hoặc đã hết hạn.';
		case 'rate_limited':
			return `Thử quá nhiều lần. Thử lại${wait}.`;
		case 'email_unavailable':
			return `Hệ thống email đang gặp sự cố. Thử lại${wait}.`;
		case 'validation_failed':
			return 'Thông tin chưa hợp lệ.';
		case 'invite_invalid':
			return 'Lời mời không hợp lệ hoặc đã hết hạn.';
		case 'event_cancelled':
			return 'Sự kiện đã bị huỷ.';
		case 'guests_exceed_capacity':
			return 'Không đủ chỗ cho thêm khách.';
		case 'impersonation_forbidden':
			return 'Không làm được khi đang xem với tư cách người khác. Bấm Thoát trước.';
		case 'not_impersonating':
			return 'Bạn không còn ở chế độ xem với tư cách người khác.';
		case 'credentials_invalid':
			return 'Email hoặc mật khẩu không đúng.';
		case 'email_taken':
			return 'Email này đã có tài khoản. Hãy đăng nhập.';
		case 'invite_redeemed':
			return 'Lời mời này đã được dùng.';
		case 'reset_invalid':
			return 'Link đặt lại mật khẩu không hợp lệ, đã dùng hoặc đã hết hạn.';
		case 'cannot_invite':
			return 'Bạn chưa được quyền mời thành viên.';
		case 'cannot_cut_root':
			return 'Không thể cắt người đứng đầu.';
		case 'creditor_no_payment':
			return 'Bạn cần thêm cách nhận tiền (tài khoản ngân hàng hoặc ảnh QR) trước khi tạo hoá đơn.';
		case 'payment_method_in_use':
			return 'Không xoá được: đây là cách nhận tiền duy nhất của bạn và còn hoá đơn chưa xong.';
		case 'bill_locked':
			return 'Đã có người trả nên không sửa được nữa. Huỷ hoá đơn rồi tạo lại.';
		case 'bill_voided':
			return 'Hoá đơn đã bị huỷ.';
		case 'not_share_party':
			return 'Chỉ người nợ hoặc người nhận tiền được làm việc này.';
		case 'creditor_share_immutable':
			return 'Phần của người nhận tiền luôn tính là đã trả.';
		case 'payload_too_large':
			return 'Ảnh quá lớn (tối đa 1 MB).';
		case 'qr_not_found':
			return 'Không tìm thấy mã QR trong ảnh. Hãy chọn ảnh chụp rõ mã QR.';
		case 'unsupported_media_type':
			return 'Chỉ nhận ảnh PNG hoặc JPEG.';
		case 'forbidden':
			return 'Bạn không có quyền làm việc này.';
		case 'not_found':
			return 'Không tìm thấy.';
		case 'service_unavailable':
			return `Máy chủ đang bận. Thử lại${wait}.`;
		default:
			return 'Có lỗi xảy ra. Thử lại sau.';
	}
}

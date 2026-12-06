<script lang="ts">
	import { page } from '$app/state';
</script>

<main>
	<h1>{page.status === 404 ? 'Không tìm thấy trang' : 'Có lỗi xảy ra'}</h1>
	<p>{page.status === 503 ? 'Máy chủ đang bận, thử lại sau ít phút.' : 'Thử tải lại trang.'}</p>
	<a href="/">Về trang chủ</a>
</main>

<style>
	main {
		padding: var(--space-8) var(--space-4);
	}
</style>

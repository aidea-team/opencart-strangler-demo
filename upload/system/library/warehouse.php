<?php
namespace Opencart\System\Library;

/**
 * Warehouse — the in-code seam between the OpenCart monolith and the Warehouse BC.
 *
 * Single owner of everything the seam needs at every touchpoint:
 *   - the read canary switch and its routing percentage (reads only),
 *   - the synchronous double-write (monolith authoritative, BC best-effort),
 *   - the ACL translation (BC aggregate -> the shape the monolith expects),
 *   - the structured logging (one JSON line per invocation).
 *
 * Every monolith call site that reads or writes warehouse stock routes through
 * here. Nothing else knows about percentages, the BC, or the translation.
 *
 * See plans/03-wrapper.md. The BC write endpoints this targets land in Block 5;
 * until then every BC call fails and is logged "bc":"fail" — by design.
 */
class Warehouse {
	private \Opencart\System\Engine\Registry $registry;
	private ?int $pct = null;

	public function __construct(\Opencart\System\Engine\Registry $registry) {
		$this->registry = $registry;
	}

	// ---- configuration ----

	private function bcUrl(): string {
		$url = getenv('BC_URL');

		return ($url !== false && $url !== '') ? rtrim($url, '/') : 'http://bc-warehouse:8000';
	}

	/**
	 * Routing percentage (0-100), read once per request from oc_setting and cached.
	 * Changeable live (SQL/Adminer, or the Block 4 GUI) with no restart.
	 */
	private function percentage(): int {
		if ($this->pct === null) {
			$this->pct = 0;

			$db = $this->registry->get('db');

			if ($db) {
				try {
					$query = $db->query("SELECT `value` FROM `" . DB_PREFIX . "setting` WHERE `key` = 'warehouse_read_pct' LIMIT 1");

					if ($query->num_rows) {
						$this->pct = max(0, min(100, (int)$query->row['value']));
					}
				} catch (\Throwable $e) {
					$this->pct = 0;
				}
			}
		}

		return $this->pct;
	}

	/** True when this read should be served by the BC (the canary draw). */
	private function readsFromBc(): bool {
		$pct = $this->percentage();

		if ($pct <= 0) {
			return false;
		}

		if ($pct >= 100) {
			return true;
		}

		return random_int(1, 100) <= $pct;
	}

	// ---- reads (canary, reads only) ----

	/**
	 * Route a product's stock. The percentage decides monolith vs BC; on a BC hit
	 * we overwrite ONLY the quantity (the ACL translates only what Warehouse owns —
	 * never name, never price). No fallback: a BC failure is meant to surface.
	 */
	public function routeProductStock(array $product): array {
		if (empty($product['product_id'])) {
			return $product;
		}

		$id = (int)$product['product_id'];

		if (!$this->readsFromBc()) {
			$this->log(['op' => 'read', 'article_id' => $id, 'served_by' => 'monolith', 'qty' => (int)($product['quantity'] ?? 0), 'pct' => $this->percentage()]);

			return $product;
		}

		try {
			$article = $this->bcGet('/articles/' . $id);
		} catch (\Throwable $e) {
			// Log the failed BC read, then re-throw: no fallback, the failure must surface.
			$this->log(['op' => 'read', 'article_id' => $id, 'served_by' => 'bc', 'result' => 'fail', 'pct' => $this->percentage()]);

			throw $e;
		}

		$product['quantity'] = (int)$article['quantity'];

		$this->log(['op' => 'read', 'article_id' => $id, 'served_by' => 'bc', 'result' => 'ok', 'qty' => (int)$article['quantity'], 'pct' => $this->percentage()]);

		return $product;
	}

	/** Route a variant's stock (same rule, applied to one option value). */
	public function routeVariantStock(int $product_id, int $variant_id, array $value): array {
		if (!$this->readsFromBc()) {
			$this->log(['op' => 'read', 'article_id' => $product_id, 'variant_id' => $variant_id, 'served_by' => 'monolith', 'qty' => (int)($value['quantity'] ?? 0), 'pct' => $this->percentage()]);

			return $value;
		}

		try {
			$article = $this->bcGet('/articles/' . $product_id);
		} catch (\Throwable $e) {
			$this->log(['op' => 'read', 'article_id' => $product_id, 'variant_id' => $variant_id, 'served_by' => 'bc', 'result' => 'fail', 'pct' => $this->percentage()]);

			throw $e;
		}

		foreach (($article['variants'] ?? []) as $variant) {
			if ((int)$variant['id'] === $variant_id) {
				$value['quantity'] = (int)$variant['quantity'];

				break;
			}
		}

		$this->log(['op' => 'read', 'article_id' => $product_id, 'variant_id' => $variant_id, 'served_by' => 'bc', 'result' => 'ok', 'qty' => (int)($value['quantity'] ?? 0), 'pct' => $this->percentage()]);

		return $value;
	}

	// ---- writes (double-write, ALWAYS both, percentage-independent) ----

	public function setQuantity(int $article_id, int $quantity, callable $legacy): void {
		$this->doubleWrite('set', $article_id, $legacy, fn() => $this->bcPut('/articles/' . $article_id . '/quantity', ['quantity' => $quantity]));
	}

	public function setVariantQuantity(int $article_id, int $variant_id, int $quantity, callable $legacy): void {
		$this->doubleWrite('set', $article_id, $legacy, fn() => $this->bcPut('/articles/' . $article_id . '/variants/' . $variant_id . '/quantity', ['quantity' => $quantity]));
	}

	public function decrement(int $article_id, int $amount, callable $legacy): void {
		$this->doubleWrite('decrement', $article_id, $legacy, fn() => $this->bcPost('/articles/' . $article_id . '/decrement', ['amount' => $amount]));
	}

	public function restock(int $article_id, int $amount, callable $legacy): void {
		$this->doubleWrite('restock', $article_id, $legacy, fn() => $this->bcPost('/articles/' . $article_id . '/restock', ['amount' => $amount]));
	}

	public function decrementVariant(int $article_id, int $variant_id, int $amount, callable $legacy): void {
		$this->doubleWrite('decrement', $article_id, $legacy, fn() => $this->bcPost('/articles/' . $article_id . '/variants/' . $variant_id . '/decrement', ['amount' => $amount]));
	}

	public function restockVariant(int $article_id, int $variant_id, int $amount, callable $legacy): void {
		$this->doubleWrite('restock', $article_id, $legacy, fn() => $this->bcPost('/articles/' . $article_id . '/variants/' . $variant_id . '/restock', ['amount' => $amount]));
	}

	/**
	 * The monolith write runs first and is authoritative (must succeed). The BC
	 * write is best-effort and its outcome logged; a BC failure never rolls back
	 * the monolith — there is no distributed transaction. The light identity check
	 * (Block 6) is how drift gets noticed.
	 */
	private function doubleWrite(string $kind, int $article_id, callable $legacy, callable $bc): void {
		$legacy();

		$bc_ok = false;
		$bc_qty = null;

		try {
			$response = $bc();
			$bc_ok = true;
			$bc_qty = isset($response['quantity']) ? (int)$response['quantity'] : null;
		} catch (\Throwable $e) {
			$bc_ok = false;
		}

		// Capture the post-write base quantity on each side, frozen at write time:
		// the log line records what was true then, not whatever the DBs hold later.
		$this->log([
			'op' => 'write',
			'kind' => $kind,
			'article_id' => $article_id,
			'monolith' => 'ok',
			'bc' => $bc_ok ? 'ok' : 'fail',
			'monolith_qty' => $this->monolithQuantity($article_id),
			'bc_qty' => $bc_qty,
		]);
	}

	/** Current base quantity in the monolith, for freezing into a write log line. */
	private function monolithQuantity(int $article_id): ?int {
		$db = $this->registry->get('db');

		if (!$db) {
			return null;
		}

		try {
			$query = $db->query("SELECT `quantity` FROM `" . DB_PREFIX . "product` WHERE `product_id` = '" . (int)$article_id . "'");

			return $query->num_rows ? (int)$query->row['quantity'] : null;
		} catch (\Throwable $e) {
			return null;
		}
	}

	// ---- HTTP to the BC (curl, tight timeouts so a missing BC never hangs a page) ----

	private function bcGet(string $path): array {
		return $this->http('GET', $path, null);
	}

	private function bcPut(string $path, array $body): array {
		return $this->http('PUT', $path, $body);
	}

	private function bcPost(string $path, array $body): array {
		return $this->http('POST', $path, $body);
	}

	private function http(string $method, string $path, ?array $body): array {
		$ch = curl_init($this->bcUrl() . $path);

		curl_setopt($ch, CURLOPT_RETURNTRANSFER, true);
		curl_setopt($ch, CURLOPT_CUSTOMREQUEST, $method);
		curl_setopt($ch, CURLOPT_CONNECTTIMEOUT_MS, 300);
		curl_setopt($ch, CURLOPT_TIMEOUT_MS, 800);

		if ($body !== null) {
			curl_setopt($ch, CURLOPT_POSTFIELDS, json_encode($body));
			curl_setopt($ch, CURLOPT_HTTPHEADER, ['Content-Type: application/json']);
		}

		$raw = curl_exec($ch);
		$status = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE);
		$error = curl_error($ch);

		curl_close($ch);

		if ($raw === false || $error) {
			throw new \RuntimeException('Warehouse BC unreachable: ' . $error);
		}

		if ($status < 200 || $status >= 300) {
			throw new \RuntimeException('Warehouse BC ' . $method . ' ' . $path . ' -> ' . $status);
		}

		$data = json_decode((string)$raw, true);

		return is_array($data) ? $data : [];
	}

	// ---- logging ----

	private function log(array $line): void {
		@file_put_contents(DIR_LOGS . 'warehouse.log', json_encode($line) . "\n", FILE_APPEND);
	}
}

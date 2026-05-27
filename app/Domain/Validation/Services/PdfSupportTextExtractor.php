<?php

declare(strict_types=1);

namespace App\Domain\Validation\Services;

final class PdfSupportTextExtractor
{
    /**
     * @param array<int, string> $expectedInvoices
     * @return array{invoice:?string,source:string,has_extractable_text:bool,text_length:int}
     */
    public function inferInvoice(string $absolutePath, array $expectedInvoices = []): array
    {
        $text = $this->extractText($absolutePath);
        $normalized = mb_strtoupper(trim((string) preg_replace('/\s+/u', ' ', $text)));
        $hasExtractableText = $normalized !== '';

        foreach ($expectedInvoices as $invoice) {
            $invoice = mb_strtoupper(trim($invoice));
            if ($invoice !== '' && str_contains($normalized, $invoice)) {
                return [
                    'invoice' => $invoice,
                    'source' => 'pdf_text',
                    'has_extractable_text' => $hasExtractableText,
                    'text_length' => mb_strlen($normalized),
                ];
            }
        }

        if (preg_match('/\b([A-Z]{2,}\d{3,})\b/u', $normalized, $matches) === 1) {
            return [
                'invoice' => $matches[1],
                'source' => 'pdf_text',
                'has_extractable_text' => $hasExtractableText,
                'text_length' => mb_strlen($normalized),
            ];
        }

        return [
            'invoice' => null,
            'source' => $hasExtractableText ? 'pdf_text' : 'none',
            'has_extractable_text' => $hasExtractableText,
            'text_length' => mb_strlen($normalized),
        ];
    }

    private function extractText(string $absolutePath): string
    {
        $raw = @file_get_contents($absolutePath);
        if (!is_string($raw) || $raw === '') {
            return '';
        }

        $chunks = [];
        if (preg_match_all('/stream\r?\n(.*?)\r?\nendstream/s', $raw, $matches) === 1) {
            foreach ($matches[1] as $stream) {
                $decoded = $this->decodeBestStreamCandidate($stream);
                $text = $this->extractOperatorsText($decoded);
                if ($text !== '') {
                    $chunks[] = $text;
                }
            }
        }

        if ($chunks === []) {
            $fallback = $this->extractOperatorsText($raw);
            if ($fallback !== '') {
                $chunks[] = $fallback;
            }
        }

        return implode(' ', $chunks);
    }

    private function decodeBestStreamCandidate(string $stream): string
    {
        $stream = trim($stream, "\r\n");
        $candidates = [$stream];

        foreach ($this->inflateCandidates($stream) as $candidate) {
            if ($candidate !== '') {
                $candidates[] = $candidate;
            }
        }

        $best = '';
        $bestScore = -1;

        foreach ($candidates as $candidate) {
            $score = mb_strlen($this->extractOperatorsText($candidate));
            if ($score > $bestScore) {
                $bestScore = $score;
                $best = $candidate;
            }
        }

        return $best;
    }

    /**
     * @return array<int, string>
     */
    private function inflateCandidates(string $stream): array
    {
        $candidates = [];

        foreach ([$stream, substr($stream, 2)] as $payload) {
            if (!is_string($payload) || $payload === '') {
                continue;
            }

            $inflated = @gzinflate($payload);
            if (is_string($inflated) && $inflated !== '') {
                $candidates[] = $inflated;
            }
        }

        $uncompressed = @gzuncompress($stream);
        if (is_string($uncompressed) && $uncompressed !== '') {
            $candidates[] = $uncompressed;
        }

        $decoded = @gzdecode($stream);
        if (is_string($decoded) && $decoded !== '') {
            $candidates[] = $decoded;
        }

        return $candidates;
    }

    private function extractOperatorsText(string $content): string
    {
        $segments = [];

        if (preg_match_all('/\(((?:\\\\.|[^\\\\)])*)\)\s*Tj/s', $content, $matches) === 1) {
            foreach ($matches[1] as $match) {
                $segments[] = $this->decodePdfString($match);
            }
        }

        if (preg_match_all('/\[(.*?)\]\s*TJ/s', $content, $matches) === 1) {
            foreach ($matches[1] as $chunk) {
                if (preg_match_all('/\(((?:\\\\.|[^\\\\)])*)\)/s', $chunk, $strings) === 1) {
                    foreach ($strings[1] as $string) {
                        $segments[] = $this->decodePdfString($string);
                    }
                }
            }
        }

        if ($segments === [] && preg_match_all('/\(((?:\\\\.|[^\\\\)])*)\)/s', $content, $matches) === 1) {
            foreach ($matches[1] as $match) {
                $decoded = $this->decodePdfString($match);
                if ($decoded !== '') {
                    $segments[] = $decoded;
                }
            }
        }

        return trim((string) preg_replace('/\s+/u', ' ', implode(' ', $segments)));
    }

    private function decodePdfString(string $value): string
    {
        $value = str_replace(['\\(', '\\)', '\\\\', '\\n', '\\r', '\\t', '\\f', '\\b'], ['(', ')', '\\', ' ', ' ', ' ', ' ', ' '], $value);
        $value = preg_replace('/\\\\([0-7]{1,3})/', ' ', $value) ?? $value;

        return trim((string) preg_replace('/\s+/u', ' ', $value));
    }
}
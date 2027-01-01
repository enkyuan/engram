<?php

namespace App\Services;

use Illuminate\Process\Exceptions\ProcessFailedException;
use Illuminate\Support\Facades\Process;

/**
 * Asks the engram command. Ranking, filtering and the store itself stay in
 * engram: this class only passes the question on and reads the answer.
 */
class Engram
{
    /**
     * Search what engram has stored.
     *
     * @param  array{source?: string, days?: int, goal?: string, limit?: int, rerank?: bool}  $options
     * @return array{hits: list<array{source: string, url: ?string, captured_at: string, excerpt: string}>, skipped: list<string>}
     *
     * @throws ProcessFailedException
     */
    public function search(string $query, array $options = []): array
    {
        $flags = ['--json'];

        foreach (['source', 'days', 'goal', 'limit'] as $name) {
            if (isset($options[$name])) {
                array_push($flags, "--{$name}", (string) $options[$name]);
            }
        }

        if ($options['rerank'] ?? false) {
            $flags[] = '--rerank';
        }

        // Given as separate words, never as one shell line, and after `--`,
        // so a query is only ever read as a query.
        $result = Process::path(config('engram.path'))
            ->timeout(config('engram.timeout'))
            ->run([...config('engram.command'), 'search', ...$flags, '--', $query])
            ->throw();

        return json_decode($result->output(), associative: true, flags: JSON_THROW_ON_ERROR);
    }
}

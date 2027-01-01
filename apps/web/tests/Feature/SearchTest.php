<?php

namespace Tests\Feature;

use Illuminate\Process\PendingProcess;
use Illuminate\Support\Facades\Process;
use Tests\TestCase;

class SearchTest extends TestCase
{
    private const ANSWER = [
        'hits' => [[
            'source' => 'pond',
            'url' => 'https://example.com/spacing',
            'captured_at' => '2027-01-01T00:00:00+00:00',
            'excerpt' => 'Spaced reviews beat cramming.',
        ]],
        'skipped' => [],
    ];

    public function test_a_search_is_answered_with_what_engram_found(): void
    {
        Process::fake(['*' => Process::result(json_encode(self::ANSWER))]);

        $this->getJson('/api/search?q=cramming')->assertOk()->assertExactJson(self::ANSWER);

        Process::assertRan(fn (PendingProcess $process) => $process->command === [
            'uv', 'run', 'engram', 'search', '--json', '--', 'cramming',
        ] && $process->path === config('engram.path'));
    }

    public function test_filters_and_reranking_are_passed_on_to_engram(): void
    {
        Process::fake(['*' => Process::result(json_encode(self::ANSWER))]);

        $this->getJson('/api/search?'.http_build_query([
            'q' => 'cramming', 'source' => 'pond', 'days' => 30, 'goal' => 'Learn faster', 'limit' => 5, 'rerank' => 1,
        ]))->assertOk();

        Process::assertRan(fn (PendingProcess $process) => $process->command === [
            'uv', 'run', 'engram', 'search', '--json',
            '--source', 'pond', '--days', '30', '--goal', 'Learn faster', '--limit', '5', '--rerank',
            '--', 'cramming',
        ]);
    }

    public function test_a_query_that_looks_like_an_option_is_still_only_a_query(): void
    {
        Process::fake(['*' => Process::result(json_encode(self::ANSWER))]);

        $this->getJson('/api/search?'.http_build_query(['q' => '--db /etc/passwd; rm -rf ~']))->assertOk();

        Process::assertRan(fn (PendingProcess $process) => array_slice($process->command, -2) === [
            '--', '--db /etc/passwd; rm -rf ~',
        ]);
    }

    public function test_a_search_needs_a_query_and_sensible_options(): void
    {
        Process::fake();

        $this->getJson('/api/search')->assertUnprocessable()->assertJsonValidationErrors('q');
        $this->getJson('/api/search?q=x&days=-1&limit=0')
            ->assertUnprocessable()
            ->assertJsonValidationErrors(['days', 'limit']);

        Process::assertNothingRan();
    }

    public function test_it_says_so_when_engram_cannot_answer(): void
    {
        Process::fake(['*' => Process::result(errorOutput: 'no such command', exitCode: 2)]);

        $this->getJson('/api/search?q=cramming')->assertServerError();
    }
}

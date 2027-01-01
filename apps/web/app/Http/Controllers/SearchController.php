<?php

namespace App\Http\Controllers;

use App\Services\Engram;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;

class SearchController extends Controller
{
    /**
     * Answer a search with engram's own results, as it gave them.
     */
    public function __invoke(Request $request, Engram $engram): JsonResponse
    {
        $asked = $request->validate([
            'q' => ['required', 'string', 'max:500'],
            'source' => ['sometimes', 'string', 'max:100'],
            'days' => ['sometimes', 'integer', 'min:0', 'max:36500'],
            'goal' => ['sometimes', 'string', 'max:500'],
            'limit' => ['sometimes', 'integer', 'min:1', 'max:50'],
            'rerank' => ['sometimes', 'boolean'],
        ]);

        $options = [...$asked, 'rerank' => $request->boolean('rerank')];
        unset($options['q']);

        return response()->json($engram->search($asked['q'], $options));
    }
}

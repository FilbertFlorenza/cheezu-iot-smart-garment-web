<?php

use App\Enums\Role;

test('forecasting pages are unavailable in the current dashboard phase', function (string $path) {
    $this->actingAs(staffUser(Role::Operator))
        ->get($path)
        ->assertNotFound();
})->with([
    '/forecasts/cloud',
    '/forecasts/network',
    '/forecasts/1',
]);

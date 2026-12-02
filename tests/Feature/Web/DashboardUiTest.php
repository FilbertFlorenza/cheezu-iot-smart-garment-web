<?php

use App\Enums\Role;
use App\Models\Device;
use App\Models\Inspection;

test('the dashboard renders database-driven statistics', function () {
    $device = Device::factory()->create(['device_code' => 'DEVICE-001']);
    Inspection::factory()->passed()->count(3)->create(['device_id' => $device->id]);
    Inspection::factory()->defective(2)->create(['device_id' => $device->id]);

    $this->actingAs(staffUser(Role::Administrator))
        ->get('/dashboard')
        ->assertOk()
        ->assertSee('Operations dashboard')
        ->assertSee('Total inspections')
        ->assertSee('25%')
        ->assertSee('DEVICE-001');
});

test('the dashboard focuses on inspections and devices', function () {
    $this->actingAs(staffUser(Role::Operator))
        ->get('/dashboard')
        ->assertOk()
        ->assertSee('Recent inspections')
        ->assertSee('Device fleet')
        ->assertDontSee('Forecast')
        ->assertDontSee('forecasts/');
});

test('the dashboard renders empty states without data', function () {
    $this->actingAs(staffUser(Role::Operator))
        ->get('/dashboard')
        ->assertOk()
        ->assertSee('No inspections recorded yet')
        ->assertSee('No devices registered.')
        ->assertDontSee('Forecast');
});

test('operators cannot access administration screens', function (string $path) {
    $operator = staffUser(Role::Operator);

    $this->actingAs($operator)->get($path)->assertForbidden();
})->with(['/users', '/users/create', '/settings']);

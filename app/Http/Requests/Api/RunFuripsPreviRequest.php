<?php

declare(strict_types=1);

namespace App\Http\Requests\Api;

use Illuminate\Foundation\Http\FormRequest;
use Illuminate\Validation\Rules\File;

final class RunFuripsPreviRequest extends FormRequest
{
    public function authorize(): bool
    {
        return true;
    }

    /**
     * @return array<string, array<int, File|string>>
     */
    public function rules(): array
    {
        return [
            'furips_zip' => ['required', File::types(['zip'])],
            'consolidado_csv' => ['required', File::types(['csv', 'txt', 'xlsx', 'xls'])],
            'facturas_pdf' => ['nullable', 'array'],
            'facturas_pdf.*' => ['file', File::types(['pdf'])],
        ];
    }
}
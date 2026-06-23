<?php

declare(strict_types=1);

namespace App\Http\Requests\Api;

use Illuminate\Foundation\Http\FormRequest;
use Illuminate\Validation\Rules\File;

final class UploadJobRequest extends FormRequest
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
            'furips1' => ['required', File::types(['txt', 'csv'])],
            'furips2' => ['required', File::types(['txt', 'csv'])],
            'excel' => ['required', File::types(['xlsx', 'xls'])],
            'facturas_objetivo' => ['nullable', 'string'],
            'facturas_pdf' => ['nullable', 'array'],
            'facturas_pdf.*' => ['file', File::types(['pdf'])],
        ];
    }
}
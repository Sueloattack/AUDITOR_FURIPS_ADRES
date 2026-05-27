<?php

declare(strict_types=1);

namespace App\Providers;

use App\Domain\Audit\Contracts\SurgicalCatalogRepository;
use App\Domain\Jobs\Contracts\JobRepository;
use App\Domain\Jobs\Services\TargetInvoiceParser;
use App\Domain\Previ\Contracts\IntelligentPreviCorrectionAdvisor;
use App\Domain\Previ\Contracts\MedicalProfessionalLookup;
use App\Infrastructure\Audit\MySqlSurgicalCatalogRepository;
use App\Infrastructure\FoxPro\FoxProMedicalProfessionalLookup;
use App\Infrastructure\Jobs\FileJobRepository;
use App\Infrastructure\OpenAi\OpenAiPreviCorrectionAdvisor;
use Illuminate\Support\ServiceProvider;

class AppServiceProvider extends ServiceProvider
{
    /**
     * Register any application services.
     */
    public function register(): void
    {
        $this->app->singleton(JobRepository::class, FileJobRepository::class);
        $this->app->singleton(TargetInvoiceParser::class);
        $this->app->singleton(SurgicalCatalogRepository::class, MySqlSurgicalCatalogRepository::class);
        $this->app->singleton(MedicalProfessionalLookup::class, FoxProMedicalProfessionalLookup::class);
        $this->app->singleton(IntelligentPreviCorrectionAdvisor::class, OpenAiPreviCorrectionAdvisor::class);
    }

    /**
     * Bootstrap any application services.
     */
    public function boot(): void
    {
        //
    }
}
